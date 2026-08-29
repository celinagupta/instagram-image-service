import os
import json
import uuid
from datetime import datetime
from aws_helper import get_client, get_resource, api_response

def handler(event, context):
    try:
        # 1. Parse request body
        body_str = event.get('body')
        if not body_str:
            return api_response(400, {"error": "Missing request body"})
            
        try:
            body = json.loads(body_str)
        except json.JSONDecodeError:
            return api_response(400, {"error": "Invalid JSON format in body"})
            
        # 2. Validate input fields
        user_id = body.get('userId')
        hashtag = body.get('hashtag')
        filename = body.get('filename')
        
        if not all([user_id, hashtag, filename]):
            return api_response(400, {
                "error": "Missing required fields. 'userId', 'hashtag', and 'filename' are required."
            })
            
        # 3. Initialize AWS clients
        bucket_name = os.environ.get('IMAGE_BUCKET_NAME', 'instagram-images-local')
        table_name = os.environ.get('METADATA_TABLE_NAME', 'ImageMetadata')
        
        s3_client = get_client('s3')
        dynamodb = get_resource('dynamodb')
        table = dynamodb.Table(table_name)
        
        # 4. Generate metadata & unique S3 Key
        image_id = str(uuid.uuid4())
        # Use safe paths: images/user_id/image_id/filename
        s3_key = f"images/{user_id}/{image_id}/{filename}"
        upload_time = datetime.utcnow().isoformat()
        
        # 5. Generate pre-signed URL for client to upload directly to S3
        try:
            # We use ClientMethod='put_object' so the client can perform an HTTP PUT
            presigned_url = s3_client.generate_presigned_url(
                ClientMethod='put_object',
                Params={
                    'Bucket': bucket_name,
                    'Key': s3_key
                },
                ExpiresIn=3600  # 1 hour expiration
            )
        except Exception as e:
            return api_response(500, {"error": f"Failed to generate pre-signed upload URL: {str(e)}"})
            
        # 6. Save metadata in DynamoDB
        metadata_item = {
            "imageId": image_id,
            "userId": user_id,
            "hashtag": hashtag,
            "filename": filename,
            "s3Key": s3_key,
            "uploadTime": upload_time,
            "status": "pending"  # It becomes active once the client uploads it to S3
        }
        
        try:
            table.put_item(Item=metadata_item)
        except Exception as e:
            return api_response(500, {"error": f"Failed to save metadata to DynamoDB: {str(e)}"})
            
        # 7. Return success response
        response_body = {
            "imageId": image_id,
            "uploadUrl": presigned_url,
            "metadata": metadata_item
        }
        return api_response(201, response_body)
        
    except Exception as e:
        return api_response(500, {"error": f"Internal Server Error: {str(e)}"})
