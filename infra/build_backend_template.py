import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]

def ref(name):
    return {"Ref": name}

def sub(value):
    return {"Fn::Sub": value}

def arn(name):
    return {"Fn::GetAtt": [name, "Arn"]}

tags = [
    {"Key": "Project", "Value": "BusTracking"},
    {"Key": "Owner", "Value": "24110355"}
]

resources = {}

def add(name, resource_type, properties, depends=None):
    resources[name] = {
        "Type": resource_type,
        "Properties": properties
    }

    if depends:
        resources[name]["DependsOn"] = depends

for name, key in [
    ("BusLocations", "busId"),
    ("Connections", "connectionId")
]:
    add(name, "AWS::DynamoDB::Table", {
        "TableName": name,
        "BillingMode": "PAY_PER_REQUEST",
        "AttributeDefinitions": [
            {"AttributeName": key, "AttributeType": "S"}
        ],
        "KeySchema": [
            {"AttributeName": key, "KeyType": "HASH"}
        ],
        "Tags": tags
    })

functions = [
    (
        "BusBroadcast",
        "bus_broadcast.py",
        3,
        {"WS_ENDPOINT": ref("WebSocketEndpoint")},
        "Connections"
    ),
    (
        "BusIngest",
        "bus_ingest.py",
        10,
        {"BROADCAST_FUNCTION": ref("BusBroadcast")},
        "BusLocations"
    ),
    (
        "BusConnectionHandler",
        "bus_connection_handler.py",
        3,
        {},
        "Connections"
    )
]

for name, filename, timeout, variables, table in functions:
    add(name + "Logs", "AWS::Logs::LogGroup", {
        "LogGroupName": "/aws/lambda/" + name,
        "RetentionInDays": 30,
        "Tags": tags
    })

    source = (root / "backend" / filename).read_text(encoding="utf-8")

    properties = {
        "FunctionName": name,
        "Runtime": "python3.13",
        "Handler": "index.lambda_handler",
        "Role": sub("arn:${AWS::Partition}:iam::${AWS::AccountId}:role/LabRole"),
        "MemorySize": 128,
        "Timeout": timeout,
        "Code": {"ZipFile": source},
        "Tags": tags
    }

    if variables:
        properties["Environment"] = {"Variables": variables}

    add(name, "AWS::Lambda::Function", properties, [
        table,
        name + "Logs"
    ])

add("BusIngestIoTPermission", "AWS::Lambda::Permission", {
    "Action": "lambda:InvokeFunction",
    "FunctionName": ref("BusIngest"),
    "Principal": "iot.amazonaws.com",
    "SourceAccount": ref("AWS::AccountId"),
    "SourceArn": sub(
        "arn:${AWS::Partition}:iot:${AWS::Region}:${AWS::AccountId}:rule/BusLocationRule"
    )
})

add("BusLocationRule", "AWS::IoT::TopicRule", {
    "RuleName": "BusLocationRule",
    "TopicRulePayload": {
        "Description": "Receive GPS data and invoke BusIngest Lambda",
        "Sql": "SELECT * FROM 'bus/location'",
        "AwsIotSqlVersion": "2016-03-23",
        "RuleDisabled": False,
        "Actions": [
            {"Lambda": {"FunctionArn": arn("BusIngest")}}
        ]
    },
    "Tags": tags
}, ["BusIngestIoTPermission"])

template = {
    "AWSTemplateFormatVersion": "2010-09-09",
    "Description": "BusTracking Week 3 backend infrastructure using existing LabRole",
    "Parameters": {
        "WebSocketEndpoint": {
            "Type": "String",
            "Default": "",
            "Description": "HTTPS API Gateway WebSocket management endpoint"
        }
    },
    "Resources": resources,
    "Outputs": {
        "BusLocationsTable": {"Value": ref("BusLocations")},
        "ConnectionsTable": {"Value": ref("Connections")},
        "BusIngestArn": {"Value": arn("BusIngest")},
        "BusBroadcastArn": {"Value": arn("BusBroadcast")},
        "BusConnectionHandlerArn": {
            "Value": arn("BusConnectionHandler")
        }
    }
}

output = root / "infra" / "backend.json"
output.write_text(json.dumps(template, indent=2), encoding="utf-8")

print("Created:", output.name)
print("Resources:", len(resources))
