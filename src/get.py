import os
import json
from aws_helper import get_client, get_resource, api_response

def handler(event, context):
    try:
        # 1. Extract imageId from path parameters
        path_params = event.get('pathParameters') or {}
        image_id = path_params.get('imageId')
        
        if not image_id:
            return api_response(400, {"error": "Missing 'imageId' in path parameters"})
            
        # 2. Initialize AWS clients
        bucket_name = os.environ.get('IMAGE_BUCKET_NAME', 'instagram-images-local')
        table_name = os.environ.get('METADATA_TABLE_NAME', 'ImageMetadata')
        
        s3_client = get_client('s3')
        dynamodb = get_resource('dynamodb')
        table = dynamodb.Table(table_name)
        
        # 3. Retrieve metadata from DynamoDB
        try:
            db_response = table.get_item(Key={"imageId": image_id})
        except Exception as e:
            return api_response(500, {"error": f"Failed to retrieve metadata from DynamoDB: {str(e)}"})
            
        item = db_response.get('Item')
        if not item:
            return api_response(404, {"error": f"Image with ID '{image_id}' not found"})
            
        s3_key = item.get('s3Key')
        if not s3_key:
            return api_response(500, {"error": "Database record is corrupted: missing 's3Key'"})
            
        # 4. Generate pre-signed S3 GET URL for downloading the image
        try:
            download_url = s3_client.generate_presigned_url(
                ClientMethod='get_object',
                Params={
                    'Bucket': bucket_name,
                    'Key': s3_key
                },
                ExpiresIn=3600  # 1 hour expiration
            )
        except Exception as e:
            return api_response(500, {"error": f"Failed to generate pre-signed download URL: {str(e)}"})
            
        # 5. Return response
        response_body = {
            "imageId": image_id,
            "downloadUrl": download_url,
            "metadata": item
        }
        return api_response(200, response_body)
        
    except Exception as e:
        return api_response(500, {"error": f"Internal Server Error: {str(e)}"})
