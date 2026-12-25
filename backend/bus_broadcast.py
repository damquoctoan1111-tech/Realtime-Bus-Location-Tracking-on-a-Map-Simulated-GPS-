import json
import os
import boto3
from boto3.dynamodb.types import TypeDeserializer

table = boto3.resource("dynamodb").Table("Connections")
deserializer = TypeDeserializer()


def get_connections():
    connections = set()
    params = {"ProjectionExpression": "connectionId"}

    while True:
        response = table.scan(**params)

        connections.update(
            item["connectionId"]
            for item in response["Items"]
        )

        if "LastEvaluatedKey" not in response:
            return connections

        params["ExclusiveStartKey"] = response["LastEvaluatedKey"]


def lambda_handler(event, context):
    messages = []

    location = event.get("location")

    if isinstance(location, dict):
        messages.append(json.dumps(location, default=float, ensure_ascii=False))
        print(json.dumps({
            "event": "broadcast_received",
            "busId": location.get("busId"),
            "timestamp": location.get("timestamp")
        }))

    for record in event.get("Records", []):
        if record.get("eventName") not in ("INSERT", "MODIFY"):
            continue

        image = record["dynamodb"].get("NewImage")

        if not image:
            continue

        location = {
            key: deserializer.deserialize(value)
            for key, value in image.items()
        }

        payload = json.dumps(
            location,
            default=float,
            ensure_ascii=False
        )

        print(payload)
        messages.append(payload)

    endpoint = os.environ.get("WS_ENDPOINT")

    if not endpoint:
        print(json.dumps({
            "event": "broadcast_waiting",
            "processed": len(messages),
            "sent": 0
        }))
        return {
            "processed": len(messages),
            "sent": 0,
            "status": "Waiting for WebSocket endpoint"
        }

    gateway = boto3.client(
        "apigatewaymanagementapi",
        endpoint_url=endpoint
    )

    connections = get_connections()
    sent = 0

    for payload in messages:
        for connection_id in list(connections):
            try:
                gateway.post_to_connection(
                    ConnectionId=connection_id,
                    Data=payload.encode("utf-8")
                )
                sent += 1

            except gateway.exceptions.GoneException:
                table.delete_item(
                    Key={"connectionId": connection_id}
                )
                connections.discard(connection_id)

    return {
        "processed": len(messages),
        "sent": sent,
        "status": "Completed"
    }
