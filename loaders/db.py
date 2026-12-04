"""Database connections. Override with environment variables if your setup differs."""
import os

import psycopg

ERP_DSN = os.getenv("ERP_DSN", "postgresql://keystone:keystone@localhost:5433/erp")
WAREHOUSE_DSN = os.getenv("WAREHOUSE_DSN", "postgresql://keystone:keystone@localhost:5433/warehouse")


def erp() -> psycopg.Connection:
    return psycopg.connect(ERP_DSN)


def warehouse() -> psycopg.Connection:
    return psycopg.connect(WAREHOUSE_DSN)