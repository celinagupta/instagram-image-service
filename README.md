# Instagram-like Image Upload & Storage Service

This project implements the service layer for a highly scalable, Instagram-like image upload and storage system. The service is built with AWS serverless technologies (**API Gateway, Lambda, S3, and DynamoDB**) and is configured to run and test locally using **LocalStack** and **AWS SAM (Serverless Application Model)**.

## Architecture & Scalability Design

```
                     +----------------------------+
                     |    Client Application      |
                     +--+-------------------+-----+
                        | (1) POST /images  ^ (2) Returns 201 + pre-signed URL
                        v                   |
                     +--+-------------------+-----+
                     |        API Gateway         |
                     +------------+---------------+
                                  |
                                  v
                     +------------+---------------+
                     |   Lambda (Upload Handler)  |
                     +---+--------------------+---+
                         |                    |
       (3a) Write Metadata                      | (3b) Generate Pre-signed URL
       status: "pending"                        |
                         v                    v
                 +-------+--------+   +-------+-------+
                 |    DynamoDB    |   |   S3 Bucket   |
                 | (ImageMetadata)|   | (Image Store) |
                 +--------+-------+   +-------+-------+
                          ^                ^  |
                          |                |  | (4) Client PUTs binary
                          |                |  |     directly to pre-signed URL
        (6) UpdateItem:   |                |  v
        status: "active"  |    (5) s3:ObjectCreated event
                          |                |
                 +--------+----------------+----+
                 |   Lambda (Status Update       |
                 |   Trigger - update_status.py) |
                 +--------------------------------+
```

### 1. High-Performance S3 Pre-signed URLs
Instead of transmitting large binary images through API Gateway and AWS Lambda (which introduces latency, memory overhead, and a 10MB payload size restriction), we employ **Pre-signed URLs**:
* **Upload:** The client makes a lightweight metadata request (`POST /images`). The Lambda function registers the image record in DynamoDB and returns a pre-signed S3 `PUT` URL. The client then uploads the raw binary file directly to S3.
* **Download:** To display/download an image (`GET /images/{imageId}`), the Lambda function generates a pre-signed S3 `GET` URL and returns it to the client for direct, secure file download.

### 2. High-Performance DynamoDB Partitioning
* **Partition Key:** `imageId` is a high-cardinality unique identifier (UUID). This guarantees even hashing and data distribution across physical partitions, preventing the "hot partition" bottlenecks associated with low-cardinality keys (like `region`).
* **Global Secondary Indexes (GSIs):**
  * `UserIndex` (Partition Key: `userId`): Optimizes lightning-fast lookups of all images uploaded by a specific user.
  * `HashtagIndex` (Partition Key: `hashtag`): Allows rapid searching of images tagged with a particular primary hashtag.

### 3. Event-Driven Status Reconciliation (S3 → Lambda Trigger)
Because the client uploads the image binary directly to S3 (bypassing Lambda entirely, per the pre-signed URL pattern above), the Upload Handler has no way of knowing when — or whether — that upload actually completes. To close this gap, every image is written to DynamoDB with `status: "pending"`, and a dedicated function (`src/update_status.py`) subscribes to S3 `ObjectCreated` events on the bucket. The moment the client's `PUT` lands in S3, S3 invokes this function directly; it parses the `imageId` straight out of the object key (`images/{userId}/{imageId}/{filename}`) and flips that item's `status` to `"active"` with a single `UpdateItem` call — O(1), no scan, no lookup table.

This is deliberately **event-driven rather than polling-based**:
* An event trigger only runs when there's actually something to react to — zero idle cost, sub-second latency.
* A scheduled poller would need either an expensive `Scan` over the whole table, or a GSI on `status` (a poor partition key choice — low cardinality, and since most items quickly become `"active"`, the `"pending"` partition stays consistently small and "hot" during bursts).
* A poller always lags behind its own interval; an event fires the instant the state actually changes.
* The handler is idempotent by construction — S3 delivers events at-least-once, and re-applying `status: "active"` to an already-active item is a safe no-op.

**Implementation note:** the notification is *not* wired using SAM's `Events: Type: S3` shorthand. That shorthand relies on an auto-generated CloudFormation custom resource to sidestep the classic S3-notification/Lambda-permission circular dependency (the bucket's notification config needs the function's ARN; the function's invoke permission needs the bucket's ARN). LocalStack's implementation of that custom resource hit an internal error during development. Instead, the template declares only the one-directional `AWS::Lambda::Permission`, and the actual `NotificationConfiguration` is wired explicitly after deploy via `./configure_s3_trigger.sh`, which calls `s3api put-bucket-notification-configuration` directly. Run it once after every `samlocal deploy`.

---

## Prerequisites
To run the service locally, you will need:
* **Python 3.7+** (with `pip` and virtual environment)
* **Docker & Docker Compose** (v2 - invoked as `docker compose`, not the legacy standalone `docker-compose` binary)
* **AWS SAM CLI** (or `samlocal` wrapper)
* **A free LocalStack Auth Token** - recent LocalStack versions require this to start the container at all, even for community/free-tier services (S3, DynamoDB, API Gateway, Lambda, IAM). Sign up at [app.localstack.cloud/sign-up?plan=free](https://app.localstack.cloud/sign-up?plan=free), grab your token, and put it in a `.env` file next to `docker-compose.yml`:
  ```
  LOCALSTACK_AUTH_TOKEN=your-token-here
  ```
  (`.env` is already gitignored - see `.env.example` for the template.)

---

## File Structure
```
Instagram/
├── docker-compose.yml       # LocalStack orchestration
├── template.yaml            # AWS SAM CloudFormation template
├── requirements.txt         # Package dependencies
├── configure_s3_trigger.sh  # Post-deploy: wires the S3 -> Lambda status-update notification
├── src/
│   ├── aws_helper.py        # Shared AWS client & response utilities
│   ├── upload.py            # Lambda: Upload metadata & generate pre-signed URL
│   ├── list_images.py       # Lambda: Search/List with User & Hashtag filters
│   ├── get.py               # Lambda: Get metadata & download URL
│   ├── delete.py            # Lambda: Delete image from S3 and DynamoDB
│   └── update_status.py     # Lambda: S3 ObjectCreated trigger - flips status to "active"
└── tests/
    └── test_app.py          # Complete mock-integration test suite (pytest + moto)
```

---

## Quick Start & Local Deployment

### 1. Start LocalStack
Spin up the local AWS infrastructure via Docker (note the space, not a hyphen - this is Compose v2):
```bash
docker compose up -d
```
Give it a few seconds to finish booting, then verify it's healthy - `s3`, `dynamodb`, `apigateway`, `lambda`, `iam`, and `cloudformation` should all report `"available"`:
```bash
curl http://localhost:4566/_localstack/health
```

### 2. Install Dependencies
Set up a python virtual environment and install the required modules:
```bash
python -m venv venv
source venv/Scripts/activate     # For Windows (PowerShell/CMD)
# source venv/bin/activate       # For Mac/Linux

pip install -r requirements.txt
```

### 3. Deploy using AWS SAM Local
Deploy the resources directly onto LocalStack using the AWS SAM CLI Local (`samlocal`):
```bash
# Install samlocal wrapper if you haven't already
pip install aws-sam-cli-local

# Build the SAM application
samlocal build

# Deploy the stack
samlocal deploy --guided
```
*(Select the default options for deployment prompt questions - answer `y` when asked whether it's okay that each function has no authorizer configured. Note: LocalStack will automatically provision the S3 bucket, DynamoDB table with indexes, API Gateway endpoints, and Lambdas).*

### 4. Wire the S3 → Status-Update Trigger
One manual step after every deploy (see the architecture note above for why this isn't automatic on LocalStack):
```bash
./configure_s3_trigger.sh
```

---

## API Specifications & Examples

Once deployed, your endpoints are available at: `http://localhost:4566/restapis/<api_id>/Prod/_user_request_/images` or through the SAM Local Router.

### 1. Upload Image & Metadata (POST)
Creates an image record in the database and yields a secure S3 upload destination.

* **Endpoint:** `POST /images`
* **Request Body:**
```json
{
  "userId": "johndoe",
  "hashtag": "travel",
  "filename": "sunset.jpg"
}
```
* **Success Response (201 Created):**
```json
{
  "imageId": "a4da2199-34c0-4d21-9be9-9b91b72b7e43",
  "uploadUrl": "https://instagram-images-local.s3.amazonaws.com/images/johndoe/a4da2199-34c0-4d21-9be9-9b91b72b7e43/sunset.jpg?AWSAccessKeyId=...",
  "metadata": {
    "imageId": "a4da2199-34c0-4d21-9be9-9b91b72b7e43",
    "userId": "johndoe",
    "hashtag": "travel",
    "filename": "sunset.jpg",
    "s3Key": "images/johndoe/a4da2199-34c0-4d21-9be9-9b91b72b7e43/sunset.jpg",
    "uploadTime": "2026-08-27T18:00:00.123456",
    "status": "pending"
  }
}
```

* **Next Step (Client Action):** Use `curl` or any HTTP client to PUT the raw image file to the `uploadUrl`:
```bash
curl -X PUT --data-binary "@/path/to/local/sunset.jpg" "<uploadUrl_from_response>"
```
* **Status transition:** the item is created with `status: "pending"`. Once this `PUT` lands in S3, an S3 event trigger (`update_status.py`, see architecture point 3 above) automatically flips it to `status: "active"` - no further client action needed.

---

### 2. Search / List Images (GET)
Retrieve images. Supports filtering by user, hashtag, or both simultaneously.

* **Endpoint:** `GET /images`
* **Filters (Query Parameters):**
  * `userId`: e.g. `?userId=johndoe`
  * `hashtag`: e.g. `?hashtag=travel`
  * Combining both: `?userId=johndoe&hashtag=travel`

* **Request Example (Filter by Hashtag):**
  `GET /images?hashtag=travel`

* **Success Response (200 OK):**
```json
{
  "count": 1,
  "items": [
    {
      "imageId": "a4da2199-34c0-4d21-9be9-9b91b72b7e43",
      "userId": "johndoe",
      "hashtag": "travel",
      "filename": "sunset.jpg",
      "s3Key": "images/johndoe/a4da2199-34c0-4d21-9be9-9b91b72b7e43/sunset.jpg",
      "uploadTime": "2026-08-27T18:00:00.123456",
      "status": "pending"
    }
  ]
}
```

---

### 3. View / Download Image (GET)
Check the existence of metadata and acquire a secure temporary pre-signed download URL.

* **Endpoint:** `GET /images/{imageId}`
* **Success Response (200 OK):**
```json
{
  "imageId": "a4da2199-34c0-4d21-9be9-9b91b72b7e43",
  "downloadUrl": "https://instagram-images-local.s3.amazonaws.com/images/johndoe/a4da2199-34c0-4d21-9be9-9b91b72b7e43/sunset.jpg?AWSAccessKeyId=...",
  "metadata": {
    "imageId": "a4da2199-34c0-4d21-9be9-9b91b72b7e43",
    "userId": "johndoe",
    "hashtag": "travel",
    "filename": "sunset.jpg",
    "s3Key": "images/johndoe/a4da2199-34c0-4d21-9be9-9b91b72b7e43/sunset.jpg",
    "uploadTime": "2026-08-27T18:00:00.123456",
    "status": "pending"
  }
}
```

---

### 4. Delete Image (DELETE)
Removes the binary file from the S3 store and permanently deletes its database metadata.

* **Endpoint:** `DELETE /images/{imageId}`
* **Success Response (200 OK):**
```json
{
  "message": "Image and associated metadata successfully deleted",
  "imageId": "a4da2199-34c0-4d21-9be9-9b91b72b7e43"
}
```

---

## Running the Automated Test Suite

A complete unit and integration test suite using **pytest** and **moto** is configured. These tests mock S3 and DynamoDB locally, ensuring you can verify all API logic, error boundaries, indices, and CRUD operations completely offline without needing LocalStack or Docker running.

Run the test suite with the following command:
```bash
python -m pytest tests/test_app.py -v
```

### What is covered (15 tests):
1. `test_upload_image_success`: Creates DB record, validates metadata, and builds pre-signed upload URL.
2. `test_upload_image_missing_fields`: Handles empty payloads or missing properties with 400 Bad Request.
3. `test_upload_image_invalid_json`: Catches syntax errors in request bodies.
4. `test_list_images_all`: Tests scan fallback logic when no query params are passed.
5. `test_list_images_filter_by_user`: Queries DynamoDB GSI `UserIndex`.
6. `test_list_images_filter_by_hashtag`: Queries DynamoDB GSI `HashtagIndex`.
7. `test_list_images_filter_by_both`: Combines GSI queries with filters.
8. `test_get_image_success`: Verifies image retrieval and builds get pre-signed URL.
9. `test_get_image_not_found`: Responds correctly with 404 on invalid image IDs.
10. `test_delete_image_success`: Fully deletes image binary from S3 and metadata row from DynamoDB.
11. `test_update_status_marks_item_active`: Simulates an S3 `ObjectCreated` event and confirms the matching item's `status` flips to `"active"`.
12. `test_update_status_is_idempotent`: Runs the same event twice (S3 delivers at-least-once) and confirms no error and the same end state.
13. `test_update_status_missing_metadata_row_does_not_raise`: Event references an `imageId` with no DynamoDB row (e.g. deleted in between) - handled gracefully, no exception.
14. `test_update_status_ignores_unrecognized_key_format`: A key that doesn't match the `images/{userId}/{imageId}/{filename}` convention is skipped rather than crashing.
15. `test_update_status_handles_multiple_records`: A single invocation batching multiple S3 records updates every referenced item.
