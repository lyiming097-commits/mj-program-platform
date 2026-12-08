"""Move parameter templates into their owning PostgreSQL product domains."""

import json
from collections import defaultdict

from .storage_v1 import DOMAIN_MODULES, _columns, _create_compatibility, q, relation


SCHEMAS = {slug: schema for slug, _name, schema in DOMAIN_MODULES}
SCHEMAS["_shared"] = "pa_shared"
SNAPSHOT_KEY = "deletedSharedParameterBindingSnapshot"


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def _owner_map(cursor, source):
    cursor.execute(f"SELECT id, domain_slug FROM {relation('pa_identity', 'product')}")
    product_owners = {str(pk): slug for pk, slug in cursor.fetchall()}
    cursor.execute(f"SELECT id, code, product_ids, payload FROM {source}")
    templates = cursor.fetchall()
    codes = {row[1] for row in templates}
    candidates = defaultdict(set)
    for _pk, code, product_ids, payload in templates:
        payload = _json(payload) or {}
        snapshot = payload.get(SNAPSHOT_KEY)
        snapshot = snapshot if isinstance(snapshot, dict) else {}
        product_ids = [
            *(_json(product_ids) or []),
            *(payload.get("productIds") or []),
            *(copy.get("productId") for copy in snapshot.get("copies", []) if isinstance(copy, dict)),
        ]
        candidates[code].update(product_owners[str(pk)] for pk in product_ids if str(pk) in product_owners)

    for slug, schema in SCHEMAS.items():
        cursor.execute(f"""SELECT source_parameter_code, product_id,
            payload->>'sourceParameterId', payload->>'productId'
            FROM {relation(schema, 'product_parameter')}""")
        for source_code, product_id, payload_source_code, payload_product_id in cursor.fetchall():
            source_code = source_code or payload_source_code
            if source_code not in codes:
                continue
            owner = product_owners.get(str(product_id or payload_product_id))
            if slug != "_shared":
                candidates[source_code].add(slug)
            if owner:
                candidates[source_code].add(owner)

    owner_by_code = {}
    for _pk, code, _product_ids, _payload in templates:
        owners = candidates[code]
        if len(owners) > 1:
            raise RuntimeError(f"参数模板 {code} 关联多个产品域，请先确认归属")
        owner_by_code[code] = next(iter(owners), "_shared")
    return owner_by_code


def _create_registry(cursor):
    registry = relation("pa_identity", "parameter")
    cursor.execute(f"CREATE TABLE {registry} (id bigint PRIMARY KEY, domain_slug text NOT NULL, code text UNIQUE NOT NULL)")
    cursor.execute(f"CREATE INDEX ON {registry} (domain_slug)")
    cursor.execute("""CREATE FUNCTION pa_identity.maintain_parameter_identity()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE owner text;
        BEGIN
          IF TG_OP = 'DELETE' THEN
            DELETE FROM pa_identity.product_archive_parameter WHERE id = OLD.id AND domain_slug = TG_ARGV[0];
            RETURN OLD;
          END IF;
          IF TG_OP = 'UPDATE' AND NEW.id <> OLD.id THEN
            RAISE EXCEPTION 'Parameter template IDs are immutable';
          END IF;
          INSERT INTO pa_identity.product_archive_parameter AS registry (id, domain_slug, code)
          VALUES (NEW.id, TG_ARGV[0], NEW.code)
          ON CONFLICT (id) DO UPDATE SET code = EXCLUDED.code
          WHERE registry.domain_slug = EXCLUDED.domain_slug
          RETURNING domain_slug INTO owner;
          IF owner IS NULL THEN
            RAISE EXCEPTION 'Parameter template cannot move between product domains';
          END IF;
          RETURN NEW;
        END $$""")


def _enforce_unique_parameter_codes(cursor):
    cursor.execute("""CREATE TABLE pa_identity.parameter_code (
        code text PRIMARY KEY, source_table text NOT NULL
    )""")
    for table in ("parameter", "product_parameter"):
        cursor.execute(f"""INSERT INTO pa_identity.parameter_code (code, source_table)
            SELECT code, %s FROM {relation('pa_identity', table)}""", [f"product_archive_{table}"])
    cursor.execute("""CREATE FUNCTION pa_identity.reserve_parameter_code()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'UPDATE' AND NEW.code IS NOT DISTINCT FROM OLD.code THEN
            RETURN NEW;
          END IF;
          IF TG_OP IN ('UPDATE', 'DELETE') THEN
            DELETE FROM pa_identity.parameter_code WHERE code = OLD.code AND source_table = TG_TABLE_NAME;
          END IF;
          IF TG_OP = 'DELETE' THEN
            RETURN OLD;
          END IF;
          INSERT INTO pa_identity.parameter_code (code, source_table) VALUES (NEW.code, TG_TABLE_NAME);
          RETURN NEW;
        END $$""")
    for table in ("parameter", "product_parameter"):
        cursor.execute(f"""CREATE TRIGGER reserve_parameter_code
            AFTER INSERT OR UPDATE OF code OR DELETE ON {relation('pa_identity', table)}
            FOR EACH ROW EXECUTE FUNCTION pa_identity.reserve_parameter_code()""")


def _move_parameter_history(cursor, owner_by_code):
    shared_history = relation("pa_shared", "history")
    for slug, schema in SCHEMAS.items():
        if slug == "_shared":
            continue
        codes = [code for code, owner in owner_by_code.items() if owner == slug]
        if codes:
            cursor.execute(f"""WITH moved AS (
                DELETE FROM {shared_history} WHERE target_type='parameter' AND target_id=ANY(%s) RETURNING *
            ) INSERT INTO {relation(schema, 'history')} SELECT * FROM moved""", [codes])


def _seed_unbound_parameters(cursor, slug, template):
    # Product copies require a product ID to edit. Seed independent reusable
    # domain templates while retaining the original unbound copy and its ID.
    cursor.execute(f"""WITH seed_rows AS (
        SELECT p.*, concat('LEGACY-PARAM-', %s, '-', p.id) AS seed_code
        FROM {relation('pa_shared', 'product_parameter')} p
        WHERE p.deleted_at IS NULL AND p.product_id IS NULL AND p.source_parameter_code IS NULL
          AND nullif(p.payload->>'productId', '') IS NULL
          AND nullif(p.payload->>'sourceParameterId', '') IS NULL
          AND coalesce(p.payload->'productIds', '[]'::jsonb) = '[]'::jsonb
          AND NOT EXISTS (
              SELECT 1 FROM {relation('pa_identity', 'product_parameter')} i
              WHERE i.code=p.payload->>'sourceProductParameterId'
          )
    )
    INSERT INTO {template}
        (code, bid, tender, scheme, tag, note, product_ids, deleted_at, payload, created_at, updated_at)
    SELECT seed_code, bid, tender, scheme, tag, note, '[]'::jsonb, NULL,
        (payload - 'productId' - 'sourceParameterId' - 'sourceProductParameterId' - 'revision') ||
        jsonb_build_object(
            'id', seed_code, 'productIds', '[]'::jsonb, 'scope', 'shared',
            'parameterScope', 'shared', 'parameterStorage', 'shared',
            'legacySourceParameterCode', code, 'legacySourceParameterRowId', id
        ),
        created_at, updated_at
    FROM seed_rows ORDER BY id""", [slug])


def _route_legacy_inserts(cursor):
    cursor.execute("""CREATE FUNCTION pa_identity.route_archive_material_insert()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE slug text; destination text; data jsonb; columns_sql text;
        BEGIN
          data := to_jsonb(NEW);
          slug := nullif(current_setting('mj.product_domain', true), '');
          IF slug IS NULL AND TG_TABLE_NAME = 'product_archive_history' THEN
            IF NEW.target_type = 'parameter' THEN
              SELECT domain_slug INTO slug FROM pa_identity.product_archive_parameter WHERE code = NEW.target_id;
            ELSIF NEW.target_type = 'commodity' THEN
              SELECT domain_slug INTO slug FROM pa_identity.product_archive_commodity WHERE id::text = NEW.target_id;
            END IF;
            slug := coalesce(slug, pa_identity.resolve_owner(TG_TABLE_NAME, data));
          END IF;
          destination := pa_identity.schema_for(coalesce(slug, '_shared'));
          IF NEW.id IS NULL THEN
            EXECUTE format('SELECT nextval(%L)', 'pa_identity.' || TG_TABLE_NAME || '_seq') INTO NEW.id;
          END IF;
          data := to_jsonb(NEW);
          SELECT string_agg(format('%I', key), ',') INTO columns_sql FROM jsonb_object_keys(data) key;
          EXECUTE format(
            'INSERT INTO %I.%I (%s) SELECT %s FROM jsonb_populate_record(NULL::%I.%I,$1) RETURNING %s',
            destination, TG_TABLE_NAME, columns_sql, columns_sql, destination, TG_TABLE_NAME, TG_ARGV[0]
          ) INTO NEW USING data;
          RETURN NEW;
        END $$""")
    for name in ("parameter", "history"):
        legacy_view = relation("public", name)
        columns = ",".join(q(column) for column in _columns(cursor, relation("pa_legacy", name)))
        cursor.execute(f"DROP TRIGGER route_write ON {legacy_view}")
        cursor.execute(f"CREATE TRIGGER route_write INSTEAD OF UPDATE OR DELETE ON {legacy_view} "
                       "FOR EACH ROW EXECUTE FUNCTION pa_identity.route_compatibility_write(%s)", [columns])
        cursor.execute(f"CREATE TRIGGER route_insert INSTEAD OF INSERT ON {legacy_view} "
                       "FOR EACH ROW EXECUTE FUNCTION pa_identity.route_archive_material_insert(%s)", [columns])


def install(connection):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(1346454593, 1)")
        source = relation("public", "parameter")
        archived_source = relation("pa_legacy", "parameter")
        copy_tables = [relation(schema, "product_parameter") for schema in SCHEMAS.values()]
        cursor.execute("LOCK TABLE " + ", ".join([source, *copy_tables]) + " IN ACCESS EXCLUSIVE MODE")
        owner_by_code = _owner_map(cursor, source)
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for table in copy_tables:
            cursor.execute("""SELECT conname FROM pg_constraint
                WHERE contype='f' AND conrelid=%s::regclass AND confrelid=%s::regclass""", [table, source])
            for name, in cursor.fetchall():
                cursor.execute(f"ALTER TABLE {table} DROP CONSTRAINT {q(name)}")
        cursor.execute(f"ALTER TABLE {source} SET SCHEMA pa_legacy")
        _create_registry(cursor)
        sequence = "pa_identity.product_archive_parameter_seq"
        cursor.execute(f"CREATE SEQUENCE {sequence}")
        cursor.execute(f"""SELECT setval(%s::regclass, greatest(
            (SELECT coalesce(max(id), 0) FROM {archived_source}),
            coalesce(pg_sequence_last_value(pg_get_serial_sequence(%s, 'id')::regclass), 0)
        ) + 1, false)""", [sequence, archived_source])

        for slug, schema in SCHEMAS.items():
            template = relation(schema, "parameter")
            cursor.execute(f"""CREATE TABLE {template}
                (LIKE {archived_source} INCLUDING CONSTRAINTS INCLUDING INDEXES INCLUDING STORAGE)""")
            cursor.execute(f"ALTER TABLE {template} ALTER COLUMN id SET DEFAULT nextval('{sequence}')")
            cursor.execute(f"""CREATE TRIGGER maintain_identity AFTER INSERT OR UPDATE OR DELETE ON {template}
                FOR EACH ROW EXECUTE FUNCTION pa_identity.maintain_parameter_identity('{slug}')""")
            codes = [code for code, owner in owner_by_code.items() if owner == slug]
            if codes:
                cursor.execute(f"INSERT INTO {template} SELECT * FROM {archived_source} WHERE code=ANY(%s)", [codes])
            if slug != "_shared":
                _seed_unbound_parameters(cursor, slug, template)

        for slug, schema in SCHEMAS.items():
            # An unbound historical copy may still reference its original template.
            referenced_template = relation("pa_identity" if slug == "_shared" else schema, "parameter")
            cursor.execute(f"""ALTER TABLE {relation(schema, 'product_parameter')}
                ADD CONSTRAINT domain_parameter_template FOREIGN KEY (source_parameter_code)
                REFERENCES {referenced_template}(code) DEFERRABLE INITIALLY DEFERRED""")
        _move_parameter_history(cursor, owner_by_code)
        _enforce_unique_parameter_codes(cursor)
        _create_compatibility(cursor, "parameter")
        _route_legacy_inserts(cursor)
        cursor.execute(f"""INSERT INTO pa_identity.migration_counts
            SELECT 'product_archive_parameter', count(*), count(*), 0 FROM {archived_source}""")
