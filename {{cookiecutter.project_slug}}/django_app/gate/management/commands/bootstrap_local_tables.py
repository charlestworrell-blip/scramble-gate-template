"""Creates and seeds the DynamoDB tables against dynamodb-local for local
development only. In real deployments the CDK stack owns table creation —
this command refuses to run unless DYNAMODB_ENDPOINT_URL is set, so it can
never be pointed at a real AWS account by accident.
"""

import boto3
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create and seed local DynamoDB tables (dynamodb-local only)"

    def handle(self, *args, **options):
        if not settings.DYNAMODB_ENDPOINT_URL:
            raise CommandError(
                "DYNAMODB_ENDPOINT_URL is not set — refusing to run against a real AWS account. "
                "This command is for dynamodb-local only."
            )

        client = boto3.client(
            "dynamodb",
            region_name=settings.AWS_REGION,
            endpoint_url=settings.DYNAMODB_ENDPOINT_URL,
        )
        existing = set(client.list_tables()["TableNames"])

        if settings.GATE_STATE_TABLE_NAME not in existing:
            client.create_table(
                TableName=settings.GATE_STATE_TABLE_NAME,
                AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
                KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
                BillingMode="PAY_PER_REQUEST",
            )
            client.get_waiter("table_exists").wait(TableName=settings.GATE_STATE_TABLE_NAME)
            client.update_time_to_live(
                TableName=settings.GATE_STATE_TABLE_NAME,
                TimeToLiveSpecification={"Enabled": True, "AttributeName": "ttl"},
            )
            self.stdout.write(self.style.SUCCESS(f"Created {settings.GATE_STATE_TABLE_NAME}"))
        else:
            self.stdout.write(f"{settings.GATE_STATE_TABLE_NAME} already exists")

        if settings.CONTENT_TABLE_NAME not in existing:
            client.create_table(
                TableName=settings.CONTENT_TABLE_NAME,
                AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
                KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
                BillingMode="PAY_PER_REQUEST",
            )
            client.get_waiter("table_exists").wait(TableName=settings.CONTENT_TABLE_NAME)
            self.stdout.write(self.style.SUCCESS(f"Created {settings.CONTENT_TABLE_NAME}"))
        else:
            self.stdout.write(f"{settings.CONTENT_TABLE_NAME} already exists")

        client.put_item(
            TableName=settings.CONTENT_TABLE_NAME,
            Item={
                "pk": {"S": "protected_text"},
                "text": {"S": "Contact our editorial desk before quoting any figures from this report."},
            },
        )
        self.stdout.write(self.style.SUCCESS("Seeded protected_text item"))
