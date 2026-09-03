import os
import json
import sys
import pytest
from moto import mock_aws
import boto3

# Ensure the src directory is in the path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../src')))

# Set dummy environment variables for tests
os.environ['AWS_DEFAULT_REGION'] = 'us-east-1'
os.environ['IMAGE_BUCKET_NAME'] = 'instagram-images-local'
os.environ['METADATA_TABLE_NAME'] = 'ImageMetadata'

# Now import handlers
import upload
import list_images
import get
import delete
import update_status

@pytest.fixture
def aws_credentials():
    """Mocked AWS Credentials for moto."""
    os.environ['AWS_ACCESS_KEY_ID'] = 'testing'
    os.environ['AWS_SECRET_ACCESS_KEY'] = 'testing'
    os.environ['AWS_SECURITY_TOKEN'] = 'testing'
    os.environ['AWS_SESSION_TOKEN'] = 'testing'

@pytest.fixture
def setup_resources(aws_credentials):
    """Setup mock S3 bucket and DynamoDB table before each test."""
    with mock_aws():
        # Initialize boto3 resources
        s3 = boto3.resource('s3', region_name='us-east-1')
        s3.create_bucket(Bucket='instagram-images-local')
        
        db = boto3.resource('dynamodb', region_name='us-east-1')
        table = db.create_table(
            TableName='ImageMetadata',
            KeySchema=[
                {'AttributeName': 'imageId', 'KeyType': 'HASH'}
            ],
            AttributeDefinitions=[
                {'AttributeName': 'imageId', 'AttributeType': 'S'},
                {'AttributeName': 'userId', 'AttributeType': 'S'},
                {'AttributeName': 'hashtag', 'AttributeType': 'S'}
            ],
            GlobalSecondaryIndexes=[
                {
                    'IndexName': 'UserIndex',
                    'KeySchema': [
                        {'AttributeName': 'userId', 'KeyType': 'HASH'}
                    ],
                    'Projection': {'ProjectionType': 'ALL'}
                },
                {
                    'IndexName': 'HashtagIndex',
                    'KeySchema': [
                        {'AttributeName': 'hashtag', 'KeyType': 'HASH'}
                    ],
                    'Projection': {'ProjectionType': 'ALL'}
                }
            ],
            BillingMode='PAY_PER_REQUEST'
        )
        yield s3, table

# --- Unit Tests for Upload API ---

def test_upload_image_success(setup_resources):
    # Construct a simulated API Gateway POST event
    event = {
        "body": json.dumps({
            "userId": "user_1",
            "hashtag": "nature",
            "filename": "mountains.jpg"
        })
    }
    
    response = upload.handler(event, None)
    
    assert response["statusCode"] == 201
    body = json.loads(response["body"])
    assert "imageId" in body
    assert "uploadUrl" in body
    assert "instagram-images-local" in body["uploadUrl"]
    assert "images/user_1" in body["uploadUrl"]
    
    # Verify DB state
    db = boto3.resource('dynamodb', region_name='us-east-1')
    table = db.Table('ImageMetadata')
    db_response = table.get_item(Key={"imageId": body["imageId"]})
    assert "Item" in db_response
    assert db_response["Item"]["userId"] == "user_1"
    assert db_response["Item"]["hashtag"] == "nature"
    assert db_response["Item"]["filename"] == "mountains.jpg"
    assert db_response["Item"]["status"] == "pending"

def test_upload_image_missing_fields(setup_resources):
    event = {
        "body": json.dumps({
            "userId": "user_1"
            # Missing hashtag and filename
        })
    }
    response = upload.handler(event, None)
    assert response["statusCode"] == 400
    body = json.loads(response["body"])
    assert "Missing required fields" in body["error"]

def test_upload_image_invalid_json(setup_resources):
    event = {
        "body": "invalid json string"
    }
    response = upload.handler(event, None)
    assert response["statusCode"] == 400
    body = json.loads(response["body"])
    assert "Invalid JSON format" in body["error"]

# --- Unit Tests for List API ---

def test_list_images_all(setup_resources):
    s3, table = setup_resources
    # Seed table
    table.put_item(Item={"imageId": "img1", "userId": "user_a", "hashtag": "sunset", "s3Key": "key1"})
    table.put_item(Item={"imageId": "img2", "userId": "user_b", "hashtag": "sunset", "s3Key": "key2"})
    table.put_item(Item={"imageId": "img3", "userId": "user_a", "hashtag": "nature", "s3Key": "key3"})
    
    event = {
        "queryStringParameters": None
    }
    response = list_images.handler(event, None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["count"] == 3

def test_list_images_filter_by_user(setup_resources):
    s3, table = setup_resources
    table.put_item(Item={"imageId": "img1", "userId": "user_a", "hashtag": "sunset", "s3Key": "key1"})
    table.put_item(Item={"imageId": "img2", "userId": "user_b", "hashtag": "sunset", "s3Key": "key2"})
    table.put_item(Item={"imageId": "img3", "userId": "user_a", "hashtag": "nature", "s3Key": "key3"})
    
    event = {
        "queryStringParameters": {"userId": "user_a"}
    }
    response = list_images.handler(event, None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["count"] == 2
    # Verify correct items are returned
    image_ids = [item["imageId"] for item in body["items"]]
    assert "img1" in image_ids
    assert "img3" in image_ids
    assert "img2" not in image_ids

def test_list_images_filter_by_hashtag(setup_resources):
    s3, table = setup_resources
    table.put_item(Item={"imageId": "img1", "userId": "user_a", "hashtag": "sunset", "s3Key": "key1"})
    table.put_item(Item={"imageId": "img2", "userId": "user_b", "hashtag": "sunset", "s3Key": "key2"})
    table.put_item(Item={"imageId": "img3", "userId": "user_a", "hashtag": "nature", "s3Key": "key3"})
    
    event = {
        "queryStringParameters": {"hashtag": "sunset"}
    }
    response = list_images.handler(event, None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["count"] == 2
    image_ids = [item["imageId"] for item in body["items"]]
    assert "img1" in image_ids
    assert "img2" in image_ids
    assert "img3" not in image_ids

def test_list_images_filter_by_both(setup_resources):
    s3, table = setup_resources
    table.put_item(Item={"imageId": "img1", "userId": "user_a", "hashtag": "sunset", "s3Key": "key1"})
    table.put_item(Item={"imageId": "img2", "userId": "user_b", "hashtag": "sunset", "s3Key": "key2"})
    table.put_item(Item={"imageId": "img3", "userId": "user_a", "hashtag": "nature", "s3Key": "key3"})
    
    event = {
        "queryStringParameters": {"userId": "user_a", "hashtag": "sunset"}
    }
    response = list_images.handler(event, None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["count"] == 1
    assert body["items"][0]["imageId"] == "img1"

# --- Unit Tests for Get Image API ---

def test_get_image_success(setup_resources):
    s3, table = setup_resources
    table.put_item(Item={
        "imageId": "test-id-123",
        "userId": "user_1",
        "hashtag": "travel",
        "filename": "vacation.png",
        "s3Key": "images/user_1/test-id-123/vacation.png"
    })
    
    event = {
        "pathParameters": {"imageId": "test-id-123"}
    }
    response = get.handler(event, None)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["imageId"] == "test-id-123"
    assert "downloadUrl" in body
    assert "images/user_1/test-id-123/vacation.png" in body["downloadUrl"]

def test_get_image_not_found(setup_resources):
    event = {
        "pathParameters": {"imageId": "non-existent-id"}
    }
    response = get.handler(event, None)
    assert response["statusCode"] == 404
    body = json.loads(response["body"])
    assert "not found" in body["error"]

# --- Unit Tests for Delete API ---

def test_delete_image_success(setup_resources):
    s3, table = setup_resources
    
    # 1. Seed DB
    table.put_item(Item={
        "imageId": "delete-me",
        "userId": "user_1",
        "s3Key": "images/user_1/delete-me/pic.jpg"
    })
    
    # 2. Seed S3
    s3_client = boto3.client('s3', region_name='us-east-1')
    s3_client.put_object(
        Bucket='instagram-images-local',
        Key='images/user_1/delete-me/pic.jpg',
        Body=b'dummy-image-data'
    )
    
    # Confirm S3 object exists
    objs = s3_client.list_objects_v2(Bucket='instagram-images-local')
    assert objs['KeyCount'] == 1
    
    # 3. Call Delete
    event = {
        "pathParameters": {"imageId": "delete-me"}
    }
    response = delete.handler(event, None)
    assert response["statusCode"] == 200
    
    # 4. Assert S3 deletion
    objs = s3_client.list_objects_v2(Bucket='instagram-images-local')
    assert objs['KeyCount'] == 0
    
    # 5. Assert DB deletion
    db_response = table.get_item(Key={"imageId": "delete-me"})
    assert "Item" not in db_response


# --- Unit Tests for Update-Status API (S3 -> Lambda trigger) ---

def _s3_created_event(key, bucket="instagram-images-local"):
    """Builds a minimal S3 ObjectCreated event, matching the shape S3 actually sends."""
    return {
        "Records": [
            {
                "eventName": "ObjectCreated:Put",
                "s3": {
                    "bucket": {"name": bucket},
                    "object": {"key": key},
                },
            }
        ]
    }


def test_update_status_marks_item_active(setup_resources):
    s3, table = setup_resources
    table.put_item(Item={
        "imageId": "status-me",
        "userId": "user_1",
        "hashtag": "travel",
        "s3Key": "images/user_1/status-me/pic.jpg",
        "status": "pending",
    })

    event = _s3_created_event("images/user_1/status-me/pic.jpg")
    response = update_status.handler(event, None)
    assert response["statusCode"] == 200

    db_response = table.get_item(Key={"imageId": "status-me"})
    assert db_response["Item"]["status"] == "active"


def test_update_status_is_idempotent(setup_resources):
    s3, table = setup_resources
    table.put_item(Item={
        "imageId": "status-twice",
        "userId": "user_1",
        "s3Key": "images/user_1/status-twice/pic.jpg",
        "status": "pending",
    })

    event = _s3_created_event("images/user_1/status-twice/pic.jpg")
    # S3 delivers events at-least-once - running the handler twice must be safe
    update_status.handler(event, None)
    update_status.handler(event, None)

    db_response = table.get_item(Key={"imageId": "status-twice"})
    assert db_response["Item"]["status"] == "active"


def test_update_status_missing_metadata_row_does_not_raise(setup_resources):
    s3, table = setup_resources
    # No matching item was ever put - simulates the row having been deleted
    # between upload and the S3 event firing.
    event = _s3_created_event("images/user_1/never-existed/pic.jpg")
    response = update_status.handler(event, None)
    assert response["statusCode"] == 200


def test_update_status_ignores_unrecognized_key_format(setup_resources):
    s3, table = setup_resources
    # A key that doesn't match images/{userId}/{imageId}/{filename}
    event = _s3_created_event("some-other-prefix/file.jpg")
    response = update_status.handler(event, None)
    assert response["statusCode"] == 200
    assert response["updated"] == []


def test_update_status_handles_multiple_records(setup_resources):
    s3, table = setup_resources
    table.put_item(Item={"imageId": "multi-1", "s3Key": "images/u/multi-1/a.jpg", "status": "pending"})
    table.put_item(Item={"imageId": "multi-2", "s3Key": "images/u/multi-2/b.jpg", "status": "pending"})

    event = {
        "Records": [
            {"s3": {"bucket": {"name": "instagram-images-local"}, "object": {"key": "images/u/multi-1/a.jpg"}}},
            {"s3": {"bucket": {"name": "instagram-images-local"}, "object": {"key": "images/u/multi-2/b.jpg"}}},
        ]
    }
    update_status.handler(event, None)

    assert table.get_item(Key={"imageId": "multi-1"})["Item"]["status"] == "active"
    assert table.get_item(Key={"imageId": "multi-2"})["Item"]["status"] == "active"
