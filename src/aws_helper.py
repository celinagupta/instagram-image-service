import os
import json
import boto3

def get_endpoint_url():
    # LocalStack injects AWS_ENDPOINT_URL in newer versions, or LOCALSTACK_HOSTNAME in older versions.
    # If running inside SAM local, host.docker.internal or localhost might be used.
    # We will prioritize AWS_ENDPOINT_URL, then construct from LOCALSTACK_HOSTNAME, 
    # and default to the standard Docker bridge gateway or localhost if needed.
    aws_endpoint = os.environ.get('AWS_ENDPOINT_URL')
    if aws_endpoint:
        return aws_endpoint
        
    localstack_host = os.environ.get('LOCALSTACK_HOSTNAME')
    if localstack_host:
        return f"http://{localstack_host}:4566"
        
    # If AWS_SAM_LOCAL is true, we are running via sam local start-api.
    # In this case, S3/DynamoDB (LocalStack) is usually running on the host machine.
    # Inside SAM local's container, the host machine is accessible via 'host.docker.internal' (Windows/Mac)
    # or the standard docker network gateway.
    if os.environ.get('AWS_SAM_LOCAL') == "true":
        return "http://host.docker.internal:4566"
        
    return None

def get_client(service_name):
    endpoint_url = get_endpoint_url()
    region_name = os.environ.get('AWS_DEFAULT_REGION', 'us-east-1')
    
    if endpoint_url:
        return boto3.client(service_name, endpoint_url=endpoint_url, region_name=region_name)
    return boto3.client(service_name)

def get_resource(service_name):
    endpoint_url = get_endpoint_url()
    region_name = os.environ.get('AWS_DEFAULT_REGION', 'us-east-1')
    
    if endpoint_url:
        return boto3.resource(service_name, endpoint_url=endpoint_url, region_name=region_name)
    return boto3.resource(service_name)

def api_response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type,X-Amz-Date,Authorization,X-Api-Key"
        },
        "body": json.dumps(body)
    }
