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
        
        # 3. Retrieve metadata from DynamoDB to get the S3 Key
        try:
            db_response = table.get_item(Key={"imageId": image_id})
        except Exception as e:
            return api_response(500, {"error": f"Failed to retrieve metadata from DynamoDB: {str(e)}"})
            
        item = db_response.get('Item')
        if not item:
            return api_response(404, {"error": f"Image with ID '{image_id}' not found"})
            
        s3_key = item.get('s3Key')
        
        # 4. Delete the file from S3 (if the key exists)
        if s3_key:
            try:
                s3_client.delete_object(Bucket=bucket_name, Key=s3_key)
            except Exception as e:
                # Log the error but proceed to delete metadata so we don't end up in an un-deletable state
                print(f"Warning: Failed to delete S3 object {s3_key}: {str(e)}")
                
        # 5. Delete metadata record from DynamoDB
        try:
            table.delete_item(Key={"imageId": image_id})
        except Exception as e:
            return api_response(500, {"error": f"Failed to delete metadata from DynamoDB: {str(e)}"})
            
        # 6. Return success response
        return api_response(200, {
            "message": "Image and associated metadata successfully deleted",
            "imageId": image_id
        })
        
    except Exception as e:
        return api_response(500, {"error": f"Internal Server Error: {str(e)}"})
