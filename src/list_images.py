import os
import json
from boto3.dynamodb.conditions import Key, Attr
from aws_helper import get_resource, api_response

def handler(event, context):
    try:
        # 1. Parse query string parameters
        query_params = event.get('queryStringParameters') or {}
        user_id = query_params.get('userId')
        hashtag = query_params.get('hashtag')
        
        # 2. Initialize DynamoDB
        table_name = os.environ.get('METADATA_TABLE_NAME', 'ImageMetadata')
        dynamodb = get_resource('dynamodb')
        table = dynamodb.Table(table_name)
        
        items = []
        
        # 3. Determine search strategy based on parameters
        if user_id and hashtag:
            # Filter by both: Query on UserIndex GSI, and use FilterExpression for hashtag
            response = table.query(
                IndexName='UserIndex',
                KeyConditionExpression=Key('userId').eq(user_id),
                FilterExpression=Attr('hashtag').eq(hashtag)
            )
            items = response.get('Items', [])
            
        elif user_id:
            # Filter by userId only: Query UserIndex GSI
            response = table.query(
                IndexName='UserIndex',
                KeyConditionExpression=Key('userId').eq(user_id)
            )
            items = response.get('Items', [])
            
        elif hashtag:
            # Filter by hashtag only: Query HashtagIndex GSI
            response = table.query(
                IndexName='HashtagIndex',
                KeyConditionExpression=Key('hashtag').eq(hashtag)
            )
            items = response.get('Items', [])
            
        else:
            # No filters: Perform a Scan (capped at 50 for safety)
            # In production, a scan is not recommended without pagination, but this serves as a fallback
            response = table.scan(Limit=50)
            items = response.get('Items', [])
            
        # 4. Return items
        return api_response(200, {"items": items, "count": len(items)})
        
    except Exception as e:
        return api_response(500, {"error": f"Internal Server Error: {str(e)}"})
