import boto3
from datetime import datetime, timezone

table = boto3.resource("dynamodb").Table("Connections")


def lambda_handler(event, context):
    request = event.get("requestContext", {})
    route = request.get("routeKey")
    connection_id = request.get("connectionId")

    if not connection_id:
        return {
            "statusCode": 400,
            "body": "Missing connectionId"
        }

    if route == "$connect":
        table.put_item(
            Item={
                "connectionId": connection_id,
                "connectedAt": datetime.now(timezone.utc)
                    .isoformat().replace("+00:00", "Z")
            }
        )

        return {
            "statusCode": 200,
            "body": "Connected"
        }

    if route == "$disconnect":
        table.delete_item(
            Key={"connectionId": connection_id}
        )

        return {
            "statusCode": 200,
            "body": "Disconnected"
        }

    return {
        "statusCode": 200,
        "body": "OK"
    }
