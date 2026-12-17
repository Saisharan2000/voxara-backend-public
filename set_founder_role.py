"""
One-shot script: set app_metadata.role = "founder" for founder@example.com.

Run from backend_v2/:
    python set_founder_role.py
"""

import os
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SERVICE_ROLE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

# UID from Supabase dashboard for founder@example.com
FOUNDER_UID = "00000000-0000-0000-0000-000000000000"

client = create_client(SUPABASE_URL, SERVICE_ROLE_KEY)

response = client.auth.admin.update_user_by_id(
    FOUNDER_UID,
    {"app_metadata": {"role": "founder"}},
)

print("Updated user:", response.user.email)
print("app_metadata:", response.user.app_metadata)
