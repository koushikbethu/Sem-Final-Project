from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .aws import assumed_clients, discover, execute
from .config import settings
from .database import Base, db_session, engine
from .models import AuditEvent, Resource, Tenant

app = FastAPI(title="Agentic FinOps Autopilot", version="1.0.0", docs_url="/docs")
bearer = HTTPBearer()

@app.on_event("startup")
def startup(): Base.metadata.create_all(engine)

class AwsConnection(BaseModel):
    organization: str = Field(min_length=2, max_length=120)
    role_arn: str = Field(pattern=r"^arn:aws:iam::\d{12}:role/.+")
    region: str = Field(default="ap-south-1", pattern=r"^[a-z]{2}-[a-z]+-\d$")

class Approval(BaseModel): resource_id: str

def audit(db: Session, tenant_id: str, event: str, actor: str, detail: str, resource_id: str | None=None):
    db.add(AuditEvent(tenant_id=tenant_id, resource_id=resource_id, event=event, actor=actor, detail=detail))

def issue_token(tenant: Tenant) -> str:
    return jwt.encode({"sub":tenant.id,"org":tenant.name,"exp":datetime.now(timezone.utc)+timedelta(hours=8)}, settings.jwt_secret, algorithm="HS256")

def current_tenant(credentials: HTTPAuthorizationCredentials=Depends(bearer), db: Session=Depends(db_session)) -> Tenant:
    try: data=jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=["HS256"]); tenant=db.get(Tenant,data["sub"])
    except (JWTError, KeyError): tenant=None
    if not tenant: raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")
    return tenant

@app.get("/healthz")
def health(): return {"ok":True,"environment":settings.environment,"actions_enabled":settings.auto_actions_enabled}

@app.post("/v1/onboarding/aws", status_code=201)
def connect_aws(body: AwsConnection, x_setup_key: str=Header(), db: Session=Depends(db_session)):
    """Validates STS access, stores only the Role ARN, and returns a tenant-scoped session token."""
    if x_setup_key != settings.setup_key: raise HTTPException(401, "Invalid onboarding key")
    if db.scalar(select(Tenant).where(Tenant.aws_role_arn == body.role_arn)):
        raise HTTPException(409, "This AWS role is already connected")
    try:
        _, principal = assumed_clients(body.role_arn, body.region)
        account_id=body.role_arn.split(":")[4]
    except Exception as exc:
        raise HTTPException(400, "Unable to assume role. Verify trust policy, ExternalId, and permissions.") from exc
    tenant=Tenant(name=body.organization, aws_role_arn=body.role_arn, aws_account_id=account_id); db.add(tenant); db.flush()
    audit(db,tenant.id,"aws_role_connected",principal,"Customer IAM role validated with STS"); db.commit()
    return {"tenant_id":tenant.id,"access_token":issue_token(tenant),"token_type":"bearer","external_id":settings.aws_external_id}

@app.post("/v1/scans")
def run_scan(tenant: Tenant=Depends(current_tenant), db: Session=Depends(db_session)):
    discovered=[]
    try:
        for region in settings.regions: discovered.extend(discover(tenant.aws_role_arn,region))
    except Exception as exc:
        audit(db,tenant.id,"scan_failed","finops-agent",str(exc)); db.commit(); raise HTTPException(502,"AWS scan failed; details saved in audit log") from exc
    for candidate in discovered:
        existing=db.scalar(select(Resource).where(Resource.tenant_id==tenant.id,Resource.aws_id==candidate["aws_id"],Resource.resource_type==candidate["resource_type"]))
        if existing:
            for key,value in candidate.items(): setattr(existing,key,value)
            resource=existing
        else:
            resource=Resource(tenant_id=tenant.id, **candidate); db.add(resource); db.flush()
        audit(db,tenant.id,"candidate_detected","finops-agent",candidate["reason"],resource.id)
        # Auto-execution is intentionally a deployment-level opt-in and never applies to EBS deletion.
        if settings.auto_actions_enabled and resource.decision == "auto_execute" and resource.resource_type != "EBS":
            result=execute(tenant.aws_role_arn,candidate); resource.executed=True; audit(db,tenant.id,"auto_action_executed","finops-agent",str(result or resource.action),resource.id)
    db.commit(); return {"candidates":len(discovered)}

@app.get("/v1/resources")
def list_resources(tenant: Tenant=Depends(current_tenant), db: Session=Depends(db_session)):
    return db.scalars(select(Resource).where(Resource.tenant_id==tenant.id).order_by(Resource.risk_score.desc())).all()

@app.get("/v1/audit-events")
def list_audit(tenant: Tenant=Depends(current_tenant), db: Session=Depends(db_session)):
    return db.scalars(select(AuditEvent).where(AuditEvent.tenant_id==tenant.id).order_by(AuditEvent.created_at.desc()).limit(100)).all()

@app.post("/v1/approvals/execute")
def approve_and_execute(body: Approval, tenant: Tenant=Depends(current_tenant), db: Session=Depends(db_session)):
    resource=db.get(Resource,body.resource_id)
    if not resource or resource.tenant_id != tenant.id: raise HTTPException(404,"Resource not found")
    if resource.decision != "approval_required": raise HTTPException(409,"This resource does not require approval")
    try: result=execute(tenant.aws_role_arn,{"aws_id":resource.aws_id,"resource_type":resource.resource_type,"region":resource.region})
    except PermissionError as exc: raise HTTPException(403,str(exc)) from exc
    resource.executed=True; audit(db,tenant.id,"approved_action_executed","human-approver",str(result or resource.action),resource.id); db.commit()
    return {"ok":True,"resource_id":resource.id,"result":result}
