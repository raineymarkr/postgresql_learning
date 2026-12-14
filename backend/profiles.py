"""Member-controlled data; sharing always means signed-in pilot members."""

from db import get_connection

TEXT_LIMITS = {"display_name": 80, "biography": 600, "interests": 300,
               "mutual_aid": 300, "operating_area": 100}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
FIELDS = (*TEXT_LIMITS, "travel_miles", "availability_days", "available")


def read_profile(username, viewer):
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT a.username, p.display_name, p.biography, p.interests, p.mutual_aid,
                   p.operating_area, p.travel_miles, p.availability_days, p.available, p.public_fields
            FROM sandbox.web_accounts a LEFT JOIN sandbox.member_profiles p USING (username)
            WHERE a.username = %s AND a.enabled
            """, (username,),
        ).fetchone()
    if not row:
        return None
    fields = row.pop("public_fields") or []
    if username == viewer:
        return {**row, "public_fields": fields}
    return {"username": username, **{key: row[key] for key in fields}}


def save_profile(actor, form):
    values = [form.get(field, "").strip() for field in TEXT_LIMITS]
    for (field, limit), value in zip(TEXT_LIMITS.items(), values):
        if len(value) > limit or "\0" in value:
            raise ValueError(f"{field.replace('_', ' ').capitalize()} must be at most {limit} characters.")
    radius = form.get("travel_miles", "").strip()
    scheduled = set(form.getlist("availability_days"))
    shared = set(form.getlist("public_fields"))
    if (radius and (not radius.isascii() or not radius.isdecimal() or len(radius) > 3 or int(radius) > 250)
            or not scheduled <= set("1234567") or not shared <= set(FIELDS)):
        raise ValueError("Check the travel radius, availability days and sharing choices.")
    with get_connection() as conn:
        current = conn.execute(
            "SELECT 1 FROM sandbox.web_accounts WHERE username = %s AND enabled AND auth_version = %s FOR SHARE",
            (actor["username"], actor["auth_version"]),
        ).fetchone()
        if not current:
            raise PermissionError("Sign in again before saving your profile.")
        conn.execute(
            """
            INSERT INTO sandbox.member_profiles
                (username, display_name, biography, interests, mutual_aid, operating_area,
                 travel_miles, availability_days, available, public_fields)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (username) DO UPDATE SET display_name = EXCLUDED.display_name,
                biography = EXCLUDED.biography, interests = EXCLUDED.interests, mutual_aid = EXCLUDED.mutual_aid,
                operating_area = EXCLUDED.operating_area, travel_miles = EXCLUDED.travel_miles,
                availability_days = EXCLUDED.availability_days, available = EXCLUDED.available,
                public_fields = EXCLUDED.public_fields
            """, (actor["username"], *values, int(radius) if radius else None,
                  sorted(map(int, scheduled)), "available" in form, sorted(shared)),
        )
