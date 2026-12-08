"""Versioned migration of each commodity's complete graph into its product domain."""
from collections import defaultdict
from re import sub

from .storage_v1 import (
    DOMAIN_MODULES, PREFIX, _columns, _create_compatibility, _records, q, relation,
)

TABLES = (
    "commodity",
    "commodity_product",
    "commodity_field",
    "commodity_option",
    "product_commodity_value",
)
MUTATION_LOCK = (1346454593, 1)


def _commodity_graph_owners(cursor, records):
    cursor.execute("SELECT id, domain_slug FROM pa_identity.product_archive_product")
    product_owners = dict(cursor.fetchall())
    references = defaultdict(set)
    for row in records["commodity_product"]:
        references[row["commodity_id"]].add(row["product_id"])
    owners = {name: {} for name in TABLES}
    for row in records["commodity"]:
        product_ids = references[row["id"]]
        if row["representative_product_id"] is not None:
            product_ids.add(row["representative_product_id"])
        domains = {product_owners.get(pk) for pk in product_ids}
        if len(domains) != 1 or None in domains:
            raise RuntimeError(f'商品 {row["id"]} 无法归入单一产品域')
        owners["commodity"][row["id"]] = domains.pop()
    for table, parent, reference in (
        ("commodity_product", "commodity", "commodity_id"),
        ("commodity_field", "commodity", "commodity_id"),
        ("commodity_option", "commodity_field", "field_id"),
        ("product_commodity_value", "commodity_field", "field_id"),
    ):
        for row in records[table]:
            domain = owners[parent].get(row[reference])
            if domain is None:
                raise RuntimeError(f'{table}:{row["id"]} 缺少父记录')
            if "product_id" in row and product_owners.get(row["product_id"]) != domain:
                raise RuntimeError(f'{table}:{row["id"]} 关联了其他产品域')
            owners[table][row["id"]] = domain
    option_fields = {option["id"]: option["field_id"] for option in records["commodity_option"]}
    for row in records["product_commodity_value"]:
        if option_fields.get(row["option_id"]) != row["field_id"]:
            raise RuntimeError(f'商品属性值 {row["id"]} 的选项不属于该字段')
    return owners


def _source_foreign_keys(cursor):
    cursor.execute(
        """
        SELECT source_ns.nspname, source.relname, constraint_row.conname,
               target_ns.nspname, target.relname, pg_get_constraintdef(constraint_row.oid)
        FROM pg_constraint constraint_row
        JOIN pg_class source ON source.oid = constraint_row.conrelid
        JOIN pg_namespace source_ns ON source_ns.oid = source.relnamespace
        JOIN pg_class target ON target.oid = constraint_row.confrelid
        JOIN pg_namespace target_ns ON target_ns.oid = target.relnamespace
        WHERE constraint_row.contype = 'f'
          AND ((source_ns.nspname = 'public' AND source.relname = ANY(%s))
            OR (target_ns.nspname = 'public' AND target.relname = ANY(%s)))
        ORDER BY source.relname, constraint_row.conname
        """,
        [[PREFIX + name for name in TABLES]] * 2,
    )
    return cursor.fetchall()


def _restore_foreign_keys(cursor, constraints):
    for source_schema, source, constraint, target_schema, target, definition in constraints:
        source_is_local = source_schema == "public" and source.removeprefix(PREFIX) in TABLES
        target_is_local = (
            target_schema == "public" and target.removeprefix(PREFIX) in TABLES
        ) or (target_schema == "pa_identity" and target == PREFIX + "product")
        scopes = [(schema, schema if target_is_local else target_schema)
                  for _, _, schema in DOMAIN_MODULES] if source_is_local else [(source_schema, "pa_identity")]
        for source_location, target_location in scopes:
            rewritten = sub(
                r"REFERENCES\s+[^\s(]+",
                f"REFERENCES {q(target_location)}.{q(target)}",
                definition,
                count=1,
            )
            cursor.execute(f"ALTER TABLE {q(source_location)}.{q(source)} ADD CONSTRAINT {q(constraint)} {rewritten}")
    for _, _, schema in DOMAIN_MODULES:
        options = relation(schema, "commodity_option")
        values = relation(schema, "product_commodity_value")
        cursor.execute(f"ALTER TABLE {options} ADD CONSTRAINT uq_pa_commodity_option_field UNIQUE (id, field_id)")
        cursor.execute(
            f"ALTER TABLE {values} ADD CONSTRAINT fk_pa_commodity_value_option_field "
            f"FOREIGN KEY (option_id, field_id) REFERENCES {options}(id, field_id) DEFERRABLE INITIALLY DEFERRED"
        )


def _compatibility_functions(cursor):
    cursor.execute("""
        CREATE FUNCTION pa_identity.maintain_commodity_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            DELETE FROM pa_identity.product_archive_commodity WHERE id = OLD.id AND domain_slug = TG_ARGV[0];
            RETURN OLD;
          END IF;
          IF TG_OP = 'UPDATE' AND NEW.id <> OLD.id THEN RAISE EXCEPTION 'Commodity IDs are immutable'; END IF;
          INSERT INTO pa_identity.product_archive_commodity AS registry(id, domain_slug, key)
          VALUES (NEW.id, TG_ARGV[0], NEW.key)
          ON CONFLICT (id) DO UPDATE SET key = excluded.key WHERE registry.domain_slug = excluded.domain_slug;
          IF NOT FOUND THEN RAISE EXCEPTION 'Commodity domain is immutable'; END IF;
          RETURN NEW;
        END $$;

        CREATE FUNCTION pa_identity.route_commodity_insert() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE slug text; destination text; data jsonb; column_sql text;
        BEGIN
          data := to_jsonb(NEW);
          IF TG_TABLE_NAME = 'product_archive_commodity' THEN
            SELECT domain_slug INTO slug FROM pa_identity.product_archive_product
              WHERE id = (data->>'representative_product_id')::bigint;
          ELSIF TG_TABLE_NAME IN ('product_archive_commodity_product', 'product_archive_commodity_field') THEN
            SELECT domain_slug INTO slug FROM pa_identity.product_archive_commodity
              WHERE id = (data->>'commodity_id')::bigint;
          ELSE
            SELECT domain_slug INTO slug FROM pa_identity.product_archive_commodity_field
              WHERE id = (data->>'field_id')::bigint;
          END IF;
          slug := coalesce(slug, nullif(current_setting('mj.product_domain', true), ''));
          destination := pa_identity.schema_for(slug);
          IF destination IS NULL OR slug = '_shared' THEN RAISE EXCEPTION 'Cannot resolve a domain for %', TG_TABLE_NAME; END IF;
          IF NEW.id IS NULL THEN
            EXECUTE format('SELECT nextval(%L)', 'pa_identity.' || TG_TABLE_NAME || '_seq') INTO NEW.id;
          END IF;
          data := to_jsonb(NEW);
          SELECT string_agg(format('%I', key), ',') INTO column_sql FROM jsonb_object_keys(data) key;
          EXECUTE format(
            'INSERT INTO %I.%I (%s) SELECT %s FROM jsonb_populate_record(NULL::%I.%I,$1) RETURNING %s',
            destination, TG_TABLE_NAME, column_sql, column_sql, destination, TG_TABLE_NAME, TG_ARGV[0]
          ) INTO NEW USING data;
          RETURN NEW;
        END $$;
    """)


def _move_history(cursor, owners):
    cursor.execute(f"SELECT id, target_id FROM {relation('pa_shared', 'history')} WHERE target_type = 'commodity'")
    ids_by_domain = defaultdict(list)
    owners_by_target = {str(pk): slug for pk, slug in owners["commodity"].items()}
    for history_id, target_id in cursor.fetchall():
        if target_id in owners_by_target:
            ids_by_domain[owners_by_target[target_id]].append(history_id)
    for slug, _, schema in DOMAIN_MODULES:
        if ids := ids_by_domain.get(slug):
            # The old row's DELETE trigger removes the routing reference.
            # The target table's INSERT trigger reuses the original history ID.
            source = relation("pa_shared", "history")
            cursor.execute(f"SELECT * FROM {source} WHERE id = ANY(%s) ORDER BY id", [ids])
            columns = [q(column.name) for column in cursor.description]
            rows = cursor.fetchall()
            cursor.execute(f"DELETE FROM {source} WHERE id = ANY(%s)", [ids])
            cursor.executemany(
                f"INSERT INTO {relation(schema, 'history')} ({','.join(columns)}) "
                f"VALUES ({','.join(['%s'] * len(columns))})",
                rows,
            )


def install(connection):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", MUTATION_LOCK)
        cursor.execute("LOCK TABLE " + ", ".join(relation("public", name) for name in TABLES) + " IN ACCESS EXCLUSIVE MODE")
        records = {name: _records(cursor, name) for name in TABLES}
        owners = _commodity_graph_owners(cursor, records)
        constraints = _source_foreign_keys(cursor)
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for source_schema, source, constraint, _, _, _ in constraints:
            cursor.execute(f"ALTER TABLE {q(source_schema)}.{q(source)} DROP CONSTRAINT {q(constraint)}")
        for table in TABLES:
            source = relation("public", table)
            archived = relation("pa_legacy", table)
            identity = relation("pa_identity", table)
            sequence = "pa_identity." + q(PREFIX + table + "_seq")
            cursor.execute(f"ALTER TABLE {source} SET SCHEMA pa_legacy")
            key_schema = ", key text NOT NULL UNIQUE" if table == "commodity" else ""
            cursor.execute(f"CREATE TABLE {identity} (id bigint PRIMARY KEY, domain_slug text NOT NULL{key_schema})")
            cursor.execute(f"CREATE INDEX ON {identity} (domain_slug)")
            cursor.execute(f"CREATE SEQUENCE {sequence}")
            cursor.execute(f"""SELECT setval(%s::regclass, greatest(
                (SELECT coalesce(max(id), 0) FROM {archived}),
                coalesce(pg_sequence_last_value(pg_get_serial_sequence(%s, 'id')::regclass), 0)
            ) + 1, false)""", [sequence, archived])
            for slug, _, schema in DOMAIN_MODULES:
                target = relation(schema, table)
                cursor.execute(
                    f"CREATE TABLE {target} (LIKE {archived} INCLUDING DEFAULTS INCLUDING GENERATED "
                    "INCLUDING CONSTRAINTS INCLUDING INDEXES INCLUDING STORAGE)"
                )
                cursor.execute(f"ALTER TABLE {target} ALTER COLUMN id SET DEFAULT nextval(%s::regclass)", [sequence])
                ids = [pk for pk, owner in owners[table].items() if owner == slug]
                if ids:
                    cursor.execute(f"INSERT INTO {target} SELECT * FROM {archived} WHERE id = ANY(%s)", [ids])
                    if cursor.rowcount != len(ids):
                        raise RuntimeError(f"{table} 商品迁移行数不一致")
                    key = ", key" if table == "commodity" else ""
                    cursor.execute(f"INSERT INTO {identity} (id, domain_slug{key}) SELECT id, %s{key} FROM {target}", [slug])
            cursor.execute("INSERT INTO pa_identity.migration_counts VALUES (%s,%s,%s,0)",
                           [PREFIX + table, len(records[table]), len(owners[table])])
        _restore_foreign_keys(cursor, constraints)
        _compatibility_functions(cursor)
        for table in TABLES:
            _create_compatibility(cursor, table)
            source = relation("public", table)
            # Keep the existing identity-based update/delete route. Inserts
            # resolve commodity parentage through the new identity tables.
            columns = ",".join(q(column) for column in _columns(cursor, relation("pa_legacy", table)))
            cursor.execute(f"DROP TRIGGER route_write ON {source}")
            cursor.execute(
                f"CREATE TRIGGER route_write INSTEAD OF UPDATE OR DELETE ON {source} "
                "FOR EACH ROW EXECUTE FUNCTION pa_identity.route_compatibility_write(%s)", [columns],
            )
            cursor.execute(
                f"CREATE TRIGGER route_insert INSTEAD OF INSERT ON {source} "
                "FOR EACH ROW EXECUTE FUNCTION pa_identity.route_commodity_insert(%s)", [columns],
            )
            function = "maintain_commodity_identity" if table == "commodity" else "maintain_identity"
            for slug, _, schema in DOMAIN_MODULES:
                cursor.execute(
                    f"CREATE TRIGGER maintain_identity AFTER INSERT OR UPDATE OR DELETE ON {relation(schema, table)} "
                    f"FOR EACH ROW EXECUTE FUNCTION pa_identity.{function}(%s)", [slug],
                )
        _move_history(cursor, owners)
