"""Least-privilege AWS integration. Credentials are only STS session credentials."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import boto3
from botocore.config import Config
from .config import settings
from .risk import risk_score, decision

AWS_CONFIG = Config(retries={"max_attempts": 5, "mode": "standard"}, connect_timeout=5, read_timeout=30)

def assumed_clients(role_arn: str, region: str):
    sts = boto3.client("sts", region_name=region, config=AWS_CONFIG)
    response = sts.assume_role(RoleArn=role_arn, RoleSessionName="agentic-finops-scan", ExternalId=settings.aws_external_id, DurationSeconds=3600)
    c = response["Credentials"]
    kwargs = {"aws_access_key_id":c["AccessKeyId"],"aws_secret_access_key":c["SecretAccessKey"],"aws_session_token":c["SessionToken"],"region_name":region,"config":AWS_CONFIG}
    return {"ec2": boto3.client("ec2", **kwargs), "rds": boto3.client("rds", **kwargs), "cloudwatch": boto3.client("cloudwatch", **kwargs)}, response["AssumedRoleUser"]["Arn"]

def tags(items: list[dict]) -> dict[str, str]: return {x["Key"].lower(): x["Value"] for x in items}
def env(t: dict[str,str]) -> str: return t.get("environment", t.get("env", "unknown")).lower()
def metric(cw, namespace, metric_name, dimensions, days=14):
    data = cw.get_metric_statistics(Namespace=namespace, MetricName=metric_name, Dimensions=dimensions, StartTime=datetime.now(timezone.utc)-timedelta(days=days), EndTime=datetime.now(timezone.utc), Period=86400, Statistics=["Average"])["Datapoints"]
    return sum(x["Average"] for x in data)/len(data) if data else 0.0

def estimated_savings(resource_type: str, instance_type: str | None = None) -> float:
    # Deliberately conservative defaults. Production deployments should replace these
    # with a Cost Explorer / pricing integration before reporting realized savings.
    return {"EC2": 25.0, "RDS": 40.0, "EBS": 8.0, "Elastic IP": 3.6}.get(resource_type, 0.0)

def discover(role_arn: str, region: str) -> list[dict]:
    clients, _ = assumed_clients(role_arn, region); ec2, rds, cw = clients["ec2"], clients["rds"], clients["cloudwatch"]
    out=[]; cutoff=datetime.now(timezone.utc)-timedelta(days=7)
    for page in ec2.get_paginator("describe_instances").paginate(Filters=[{"Name":"instance-state-name","Values":["running"]}]):
      for reservation in page["Reservations"]:
       for instance in reservation["Instances"]:
        t=tags(instance.get("Tags",[])); cpu=metric(cw,"AWS/EC2","CPUUtilization",[{"Name":"InstanceId","Value":instance["InstanceId"]}]); network=metric(cw,"AWS/EC2","NetworkIn",[{"Name":"InstanceId","Value":instance["InstanceId"]}])+metric(cw,"AWS/EC2","NetworkOut",[{"Name":"InstanceId","Value":instance["InstanceId"]}])
        if cpu < 10 and network < 5*1024*1024:
          e=env(t); owner=t.get("owner","unassigned"); score=risk_score(e, owner_known=owner != "unassigned"); out.append({"aws_id":instance["InstanceId"],"resource_type":"EC2","region":region,"environment":e,"owner":owner,"status":"running","action":"stop","risk_score":score,"decision":decision(score),"estimated_monthly_savings":estimated_savings("EC2", instance.get("InstanceType")),"reason":f"CPU {cpu:.2f}% and network {network/1024/1024:.2f} MB/day across 14 days"})
    for volume in ec2.describe_volumes(Filters=[{"Name":"status","Values":["available"]}])["Volumes"]:
      if volume["CreateTime"] < cutoff:
        t=tags(volume.get("Tags",[])); e=env(t); owner=t.get("owner","unassigned"); score=risk_score(e, irreversible=True, idle_days=8, owner_known=owner != "unassigned"); out.append({"aws_id":volume["VolumeId"],"resource_type":"EBS","region":region,"environment":e,"owner":owner,"status":"available","action":"snapshot_delete","risk_score":score,"decision":decision(score),"estimated_monthly_savings":estimated_savings("EBS"),"reason":"Unattached EBS volume older than 7 days"})
    for address in ec2.describe_addresses()["Addresses"]:
      if not address.get("AssociationId"):
        score=risk_score("unknown", owner_known=False); out.append({"aws_id":address["AllocationId"],"resource_type":"Elastic IP","region":region,"environment":"unknown","owner":"unassigned","status":"unassociated","action":"release","risk_score":score,"decision":decision(score),"estimated_monthly_savings":estimated_savings("Elastic IP"),"reason":"Unassociated Elastic IP (age confirmation required before release)"})
    for db in rds.describe_db_instances()["DBInstances"]:
      # RDS DescribeDBInstances does not include tags; fetch them explicitly.
      t=tags(rds.list_tags_for_resource(ResourceName=db["DBInstanceArn"]).get("TagList",[])); e=env(t)
      if e in ("dev","staging","test"):
        dims=[{"Name":"DBInstanceIdentifier","Value":db["DBInstanceIdentifier"]}]; cpu=metric(cw,"AWS/RDS","CPUUtilization",dims); conns=metric(cw,"AWS/RDS","DatabaseConnections",dims,2)
        if cpu < 5 and conns == 0:
          owner=t.get("owner","unassigned"); score=risk_score(e, owner_known=owner != "unassigned"); out.append({"aws_id":db["DBInstanceIdentifier"],"resource_type":"RDS","region":region,"environment":e,"owner":owner,"status":db["DBInstanceStatus"],"action":"stop","risk_score":score,"decision":decision(score),"estimated_monthly_savings":estimated_savings("RDS"),"reason":f"CPU {cpu:.2f}% for 14 days and no database connections for 48 hours"})
    return out

def execute(role_arn: str, resource: dict):
    if not settings.auto_actions_enabled: raise PermissionError("Real actions are disabled. Set AUTO_ACTIONS_ENABLED=true only after change-control approval.")
    clients,_=assumed_clients(role_arn,resource["region"]); ec2,rds=clients["ec2"],clients["rds"]
    if resource["resource_type"] == "EC2": ec2.stop_instances(InstanceIds=[resource["aws_id"]])
    elif resource["resource_type"] == "RDS": rds.stop_db_instance(DBInstanceIdentifier=resource["aws_id"])
    elif resource["resource_type"] == "EBS":
      snap=ec2.create_snapshot(VolumeId=resource["aws_id"], Description="Agentic FinOps restore snapshot")["SnapshotId"]; ec2.get_waiter("snapshot_completed").wait(SnapshotIds=[snap]); ec2.delete_volume(VolumeId=resource["aws_id"]); return {"snapshot_id":snap}
    elif resource["resource_type"] == "Elastic IP": ec2.release_address(AllocationId=resource["aws_id"])

def restore(role_arn: str, resource: dict):
    """Restore only actions with a safe, direct rollback path."""
    clients,_=assumed_clients(role_arn,resource["region"]); ec2,rds=clients["ec2"],clients["rds"]
    if resource["resource_type"] == "EC2": ec2.start_instances(InstanceIds=[resource["aws_id"]]); return {"restored":"EC2"}
    if resource["resource_type"] == "RDS": rds.start_db_instance(DBInstanceIdentifier=resource["aws_id"]); return {"restored":"RDS"}
    raise PermissionError("This action has no safe automated restore path.")
