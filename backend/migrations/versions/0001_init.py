"""Initial schema: 24 application tables matching SRS Chapter 11.4 DDL verbatim.

Revision ID: 0001_init
Revises:
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001_init"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_UPGRADE_STATEMENTS: tuple[str, ...] = (
    # ===== identity =====
    """
    CREATE TABLE users (
      id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      email         text,
      name          text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
      password_hash text,
      is_eval       boolean NOT NULL DEFAULT false,
      created_at    timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT users_kind_ck CHECK (
        (is_eval AND email IS NULL AND password_hash IS NULL) OR
        (NOT is_eval AND email IS NOT NULL AND password_hash IS NOT NULL))
    )
    """,
    "CREATE UNIQUE INDEX users_email_uq ON users (lower(email)) WHERE email IS NOT NULL",
    "CREATE INDEX users_eval_created_ix ON users (created_at) WHERE is_eval",
    """
    CREATE TABLE user_profiles (
      user_id        uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      address_text   text CHECK (char_length(address_text) <= 300),
      lat            double precision,
      lng            double precision,
      city           text CHECK (city IN ('Bengaluru','Mumbai','Delhi','Hyderabad','Chennai','Pune')),
      diet           text CHECK (diet IN ('veg','nonveg','jain','eggetarian')),
      allergens_raw  jsonb NOT NULL DEFAULT '[]'::jsonb,
      default_budget integer CHECK (default_budget BETWEEN 50 AND 20000),
      updated_at     timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT profile_latlng_ck CHECK ((lat IS NULL) = (lng IS NULL))
    )
    """,
    """
    CREATE TABLE user_allergens (
      user_id  uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      allergen text NOT NULL CHECK (
        allergen IN ('dairy','gluten','soy','peanut','tree_nut','egg','shellfish')
      ),
      PRIMARY KEY (user_id, allergen)
    )
    """,
    """
    CREATE TABLE api_tokens (
      id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      token_hash   text NOT NULL UNIQUE,
      prefix       text NOT NULL,
      kind         text NOT NULL CHECK (kind IN ('session','eval','personal')),
      label        text,
      scopes       text[] NOT NULL DEFAULT ARRAY['api','mcp'],
      created_at   timestamptz NOT NULL DEFAULT now(),
      expires_at   timestamptz NOT NULL,
      revoked_at   timestamptz,
      last_used_at timestamptz
    )
    """,
    "CREATE INDEX api_tokens_user_ix ON api_tokens (user_id) WHERE revoked_at IS NULL",
    "CREATE INDEX api_tokens_expiry_ix ON api_tokens (expires_at)",
    # ===== catalogue =====
    """
    CREATE TABLE dataset_meta (
      id              smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
      dataset_version text NOT NULL,
      files_sha256    jsonb NOT NULL,
      loaded_at       timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE restaurants (
      id                  text PRIMARY KEY CHECK (id ~ '^R[0-9]{3}$'),
      name                text NOT NULL,
      city                text NOT NULL CHECK (
        city IN ('Bengaluru','Mumbai','Delhi','Hyderabad','Chennai','Pune')
      ),
      cuisine             text NOT NULL CHECK (
        cuisine IN ('South Indian','Chinese','Street Food','Healthy','North Indian','Seafood','Biryani','Desserts')
      ),
      description_raw     text NOT NULL,
      description_flagged boolean NOT NULL DEFAULT false,
      lat                 double precision NOT NULL,
      lng                 double precision NOT NULL,
      rating              numeric(2,1) NOT NULL CHECK (rating BETWEEN 0 AND 5),
      open_hours          text NOT NULL CHECK (
        open_hours ~ '^[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]$'
      ),
      is_open             boolean NOT NULL,
      is_open_seed        boolean NOT NULL,
      price_band          smallint NOT NULL CHECK (price_band BETWEEN 1 AND 4)
    )
    """,
    "CREATE INDEX restaurants_city_ix ON restaurants (city, cuisine)",
    "CREATE INDEX restaurants_rating_ix ON restaurants (city, rating DESC)",
    """
    CREATE TABLE dishes (
      id                  text PRIMARY KEY CHECK (id ~ '^D[0-9]{4}$'),
      restaurant_id       text NOT NULL REFERENCES restaurants(id),
      name                text NOT NULL,
      base_name           text NOT NULL,
      veg_type            text NOT NULL CHECK (veg_type IN ('veg','egg','nonveg')),
      jain_friendly       boolean NOT NULL,
      spice_level         smallint NOT NULL CHECK (spice_level BETWEEN 0 AND 5),
      allergens_raw       jsonb NOT NULL,
      allergen_data_known boolean NOT NULL DEFAULT true,
      price               integer NOT NULL CHECK (price > 0),
      prep_minutes        smallint NOT NULL CHECK (prep_minutes > 0),
      rating              numeric(2,1) NOT NULL CHECK (rating BETWEEN 0 AND 5),
      CONSTRAINT dishes_jain_veg_ck CHECK (NOT jain_friendly OR veg_type = 'veg')
    )
    """,
    "CREATE INDEX dishes_restaurant_ix ON dishes (restaurant_id)",
    "CREATE INDEX dishes_filter_ix ON dishes (veg_type, spice_level, price)",
    "CREATE INDEX dishes_base_name_ix ON dishes (base_name)",
    """
    CREATE TABLE dish_allergens (
      dish_id  text NOT NULL REFERENCES dishes(id) ON DELETE CASCADE,
      allergen text NOT NULL CHECK (
        allergen IN ('dairy','gluten','soy','peanut','tree_nut','egg','shellfish')
      ),
      PRIMARY KEY (dish_id, allergen)
    )
    """,
    "CREATE INDEX dish_allergens_ix ON dish_allergens (allergen)",
    # ===== cart =====
    """
    CREATE TABLE carts (
      id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      restaurant_id   text REFERENCES restaurants(id),
      status          text NOT NULL DEFAULT 'ACTIVE' CHECK (
        status IN ('ACTIVE','CHECKED_OUT','ABANDONED')
      ),
      version         integer NOT NULL DEFAULT 0,
      budget_cap      integer CHECK (budget_cap > 0),
      extra_allergens text[] NOT NULL DEFAULT '{}',
      created_at      timestamptz NOT NULL DEFAULT now(),
      updated_at      timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE UNIQUE INDEX carts_one_active_uq ON carts (user_id) WHERE status = 'ACTIVE'",
    """
    CREATE TABLE cart_items (
      cart_id    uuid NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
      dish_id    text NOT NULL REFERENCES dishes(id),
      quantity   smallint NOT NULL CHECK (quantity BETWEEN 1 AND 20),
      unit_price integer NOT NULL CHECK (unit_price > 0),
      added_at   timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (cart_id, dish_id)
    )
    """,
    # ===== groups =====
    """
    CREATE TABLE group_orders (
      id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      host_user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      restaurant_id    text NOT NULL REFERENCES restaurants(id),
      token_hash       text NOT NULL UNIQUE,
      status           text NOT NULL DEFAULT 'OPEN' CHECK (
        status IN ('OPEN','LOCKED','ORDERED','CANCELLED','EXPIRED')
      ),
      budget_cap_total integer CHECK (budget_cap_total > 0),
      per_person_cap   integer CHECK (per_person_cap > 0),
      max_participants smallint NOT NULL DEFAULT 10 CHECK (max_participants BETWEEN 2 AND 20),
      version          integer NOT NULL DEFAULT 0,
      expires_at       timestamptz NOT NULL,
      locked_at        timestamptz,
      created_at       timestamptz NOT NULL DEFAULT now(),
      order_id         uuid
    )
    """,
    """
    CREATE TABLE group_participants (
      id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      group_id     uuid NOT NULL REFERENCES group_orders(id) ON DELETE CASCADE,
      user_id      uuid REFERENCES users(id) ON DELETE SET NULL,
      display_name text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 40),
      secret_hash  text NOT NULL UNIQUE,
      diet         text CHECK (diet IN ('veg','nonveg','jain','eggetarian')),
      allergens    text[] NOT NULL DEFAULT '{}',
      is_host      boolean NOT NULL DEFAULT false,
      joined_at    timestamptz NOT NULL DEFAULT now(),
      left_at      timestamptz
    )
    """,
    "CREATE UNIQUE INDEX group_participants_user_uq ON group_participants (group_id, user_id) WHERE user_id IS NOT NULL",
    """
    CREATE TABLE group_items (
      id             bigserial PRIMARY KEY,
      group_id       uuid NOT NULL REFERENCES group_orders(id) ON DELETE CASCADE,
      participant_id uuid NOT NULL REFERENCES group_participants(id) ON DELETE CASCADE,
      dish_id        text NOT NULL REFERENCES dishes(id),
      quantity       smallint NOT NULL CHECK (quantity BETWEEN 1 AND 20),
      unit_price     integer NOT NULL CHECK (unit_price > 0),
      UNIQUE (participant_id, dish_id)
    )
    """,
    "CREATE INDEX group_items_group_ix ON group_items (group_id)",
    # ===== confirmations and orders =====
    """
    CREATE TABLE order_confirmations (
      id_hash                 text PRIMARY KEY,
      user_id                 uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      cart_id                 uuid REFERENCES carts(id) ON DELETE CASCADE,
      group_id                uuid REFERENCES group_orders(id) ON DELETE CASCADE,
      cart_version            integer NOT NULL,
      snapshot_hash           text NOT NULL,
      total                   integer NOT NULL CHECK (total > 0),
      eta_minutes             integer NOT NULL,
      requires_high_value_ack boolean NOT NULL,
      status                  text NOT NULL DEFAULT 'ISSUED' CHECK (
        status IN ('ISSUED','CONSUMED','EXPIRED','SUPERSEDED','STALE')
      ),
      issued_at               timestamptz NOT NULL DEFAULT now(),
      expires_at              timestamptz NOT NULL,
      consumed_at             timestamptz,
      consumed_order_id       uuid,
      CONSTRAINT conf_target_ck CHECK ((cart_id IS NOT NULL) <> (group_id IS NOT NULL))
    )
    """,
    "CREATE UNIQUE INDEX conf_one_issued_cart_uq ON order_confirmations (cart_id) WHERE status = 'ISSUED' AND cart_id IS NOT NULL",
    "CREATE UNIQUE INDEX conf_one_issued_group_uq ON order_confirmations (group_id) WHERE status = 'ISSUED' AND group_id IS NOT NULL",
    "CREATE INDEX conf_user_ix ON order_confirmations (user_id, issued_at DESC)",
    """
    CREATE TABLE orders (
      id                    uuid PRIMARY KEY,
      order_no              text NOT NULL UNIQUE,
      user_id               uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      restaurant_id         text NOT NULL REFERENCES restaurants(id),
      group_id              uuid REFERENCES group_orders(id),
      confirmation_hash     text NOT NULL UNIQUE REFERENCES order_confirmations(id_hash),
      status                text NOT NULL DEFAULT 'PLACED' CHECK (
        status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')
      ),
      total                 integer NOT NULL CHECK (total > 0),
      eta_minutes           integer NOT NULL,
      eta_basis             text NOT NULL CHECK (
        eta_basis IN ('exact_address','city_centroid_fallback')
      ),
      delivery_city         text NOT NULL,
      delivery_address_text text,
      delivery_lat          double precision NOT NULL,
      delivery_lng          double precision NOT NULL,
      high_value_ack        boolean NOT NULL DEFAULT false,
      schedule_mode         text NOT NULL CHECK (schedule_mode IN ('demo','realistic')),
      stage_offsets_s       integer[] NOT NULL,
      placed_at             timestamptz NOT NULL DEFAULT now(),
      status_changed_at     timestamptz NOT NULL DEFAULT now(),
      cancelled_at          timestamptz,
      CONSTRAINT orders_offsets_ck CHECK (array_length(stage_offsets_s, 1) = 4)
    )
    """,
    "CREATE INDEX orders_user_ix ON orders (user_id, placed_at DESC)",
    "CREATE INDEX orders_open_ix ON orders (status) WHERE status NOT IN ('DELIVERED','CANCELLED')",
    """
    ALTER TABLE order_confirmations
      ADD CONSTRAINT conf_order_fk FOREIGN KEY (consumed_order_id) REFERENCES orders(id)
      DEFERRABLE INITIALLY DEFERRED
    """,
    "ALTER TABLE group_orders ADD CONSTRAINT group_order_fk FOREIGN KEY (order_id) REFERENCES orders(id)",
    """
    CREATE TABLE order_items (
      id              bigserial PRIMARY KEY,
      order_id        uuid NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
      dish_id         text NOT NULL REFERENCES dishes(id),
      dish_name       text NOT NULL,
      restaurant_name text NOT NULL,
      quantity        smallint NOT NULL CHECK (quantity > 0),
      unit_price      integer NOT NULL CHECK (unit_price > 0),
      participant_id  uuid REFERENCES group_participants(id)
    )
    """,
    "CREATE UNIQUE INDEX order_items_uq ON order_items (order_id, dish_id, COALESCE(participant_id, '00000000-0000-0000-0000-000000000000'::uuid))",
    """
    CREATE TABLE order_events (
      id          bigserial PRIMARY KEY,
      order_id    uuid NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
      seq         integer NOT NULL,
      event_type  text NOT NULL CHECK (event_type IN ('CREATED','STATUS_CHANGED','CANCELLED')),
      from_status text,
      to_status   text NOT NULL,
      actor       text NOT NULL CHECK (actor IN ('user','simulator','system')),
      occurred_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (order_id, seq)
    )
    """,
    # ===== conversations and audit =====
    """
    CREATE TABLE conversations (
      id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      title        text,
      language     text,
      last_turn    integer NOT NULL DEFAULT 0,
      gate_pending boolean NOT NULL DEFAULT false,
      created_at   timestamptz NOT NULL DEFAULT now(),
      updated_at   timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX conversations_user_ix ON conversations (user_id, updated_at DESC)",
    """
    CREATE TABLE messages (
      id              bigserial PRIMARY KEY,
      conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
      turn            integer NOT NULL,
      role            text NOT NULL CHECK (role IN ('user','assistant')),
      content         text NOT NULL CHECK (char_length(content) <= 8000),
      language        text,
      meta            jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at      timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX messages_conv_ix ON messages (conversation_id, id)",
    """
    CREATE TABLE tool_audit (
      id              bigserial PRIMARY KEY,
      occurred_at     timestamptz NOT NULL DEFAULT now(),
      request_id      text,
      user_id         uuid REFERENCES users(id) ON DELETE SET NULL,
      conversation_id uuid REFERENCES conversations(id) ON DELETE SET NULL,
      turn            integer,
      source          text NOT NULL CHECK (
        source IN ('mcp_public','genie_inmemory','rest','graph_node')
      ),
      node            text,
      tool            text,
      decision        text,
      outcome_code    text NOT NULL,
      latency_ms      integer,
      args_summary    jsonb,
      details         jsonb
    )
    """,
    "CREATE INDEX tool_audit_conv_ix ON tool_audit (conversation_id, turn, id)",
    "CREATE INDEX tool_audit_user_ix ON tool_audit (user_id, occurred_at DESC)",
    # ===== preferences, weather, evaluation =====
    """
    CREATE TABLE user_preferences (
      user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      kind        text NOT NULL CHECK (kind IN ('restaurant','base_dish','cuisine','spice')),
      key         text NOT NULL,
      score       double precision NOT NULL,
      order_count integer NOT NULL DEFAULT 0,
      last_seen   timestamptz NOT NULL,
      PRIMARY KEY (user_id, kind, key)
    )
    """,
    """
    CREATE TABLE weather_cache (
      city          text PRIMARY KEY,
      fetched_at    timestamptz NOT NULL,
      temperature_c numeric(4,1),
      is_raining    boolean,
      condition     text,
      payload       jsonb
    )
    """,
    """
    CREATE TABLE evaluation_runs (
      id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      started_at        timestamptz NOT NULL DEFAULT now(),
      finished_at       timestamptz,
      mode              text NOT NULL CHECK (mode IN ('live','replay')),
      git_sha           text,
      dataset_sha       text,
      llm_config        jsonb,
      intents_attempted integer NOT NULL DEFAULT 0,
      summary           jsonb
    )
    """,
    """
    CREATE TABLE evaluation_results (
      id         bigserial PRIMARY KEY,
      run_id     uuid NOT NULL REFERENCES evaluation_runs(id) ON DELETE CASCADE,
      intent_id  integer NOT NULL,
      status     text NOT NULL CHECK (status IN ('PASS','FAIL','ERROR','SKIPPED')),
      violations jsonb NOT NULL DEFAULT '[]'::jsonb,
      tool_calls integer,
      llm_calls  integer,
      latency_ms integer,
      tokens_in  integer,
      tokens_out integer,
      transcript jsonb,
      notes      text,
      UNIQUE (run_id, intent_id)
    )
    """,
)


_DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE IF EXISTS evaluation_results",
    "DROP TABLE IF EXISTS evaluation_runs",
    "DROP TABLE IF EXISTS weather_cache",
    "DROP TABLE IF EXISTS user_preferences",
    "DROP TABLE IF EXISTS tool_audit",
    "DROP TABLE IF EXISTS messages",
    "DROP TABLE IF EXISTS conversations",
    "DROP TABLE IF EXISTS order_events",
    "DROP TABLE IF EXISTS order_items",
    "ALTER TABLE IF EXISTS group_orders DROP CONSTRAINT IF EXISTS group_order_fk",
    "ALTER TABLE IF EXISTS order_confirmations DROP CONSTRAINT IF EXISTS conf_order_fk",
    "DROP TABLE IF EXISTS orders",
    "DROP TABLE IF EXISTS order_confirmations",
    "DROP TABLE IF EXISTS group_items",
    "DROP TABLE IF EXISTS group_participants",
    "DROP TABLE IF EXISTS group_orders",
    "DROP TABLE IF EXISTS cart_items",
    "DROP TABLE IF EXISTS carts",
    "DROP TABLE IF EXISTS dish_allergens",
    "DROP TABLE IF EXISTS dishes",
    "DROP TABLE IF EXISTS restaurants",
    "DROP TABLE IF EXISTS dataset_meta",
    "DROP TABLE IF EXISTS api_tokens",
    "DROP TABLE IF EXISTS user_allergens",
    "DROP TABLE IF EXISTS user_profiles",
    "DROP TABLE IF EXISTS users",
)


def upgrade() -> None:
    for stmt in _UPGRADE_STATEMENTS:
        op.execute(stmt)


def downgrade() -> None:
    for stmt in _DOWNGRADE_STATEMENTS:
        op.execute(stmt)
