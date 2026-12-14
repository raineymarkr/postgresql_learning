-- Requires migration 020 (web accounts) and the versioned runner.
CREATE TABLE sandbox.member_profiles (
    username text PRIMARY KEY REFERENCES sandbox.web_accounts(username),
    display_name text NOT NULL DEFAULT '' CHECK (char_length(display_name) <= 80),
    biography text NOT NULL DEFAULT '' CHECK (char_length(biography) <= 600),
    interests text NOT NULL DEFAULT '' CHECK (char_length(interests) <= 300),
    mutual_aid text NOT NULL DEFAULT '' CHECK (char_length(mutual_aid) <= 300),
    operating_area text NOT NULL DEFAULT '' CHECK (char_length(operating_area) <= 100),
    travel_miles smallint CHECK (travel_miles BETWEEN 0 AND 250),
    availability_days smallint[] NOT NULL DEFAULT '{}' CHECK (availability_days <@ ARRAY[1,2,3,4,5,6,7]::smallint[]),
    available boolean NOT NULL DEFAULT false,
    public_fields text[] NOT NULL DEFAULT '{}' CHECK (
        public_fields <@ ARRAY['display_name','biography','interests','mutual_aid','operating_area',
                              'travel_miles','availability_days','available']::text[]
    )
);
