"""Move certificate materials into the fixed product-domain schemas.

The public ``product_archive_certificate`` and binding views remain readable by
legacy consumers.  Domain requests use PostgreSQL's search_path and therefore
hit the physical per-domain tables directly.
"""
from collections import defaultdict
import json

from . import DOMAIN_MODULES, BY_SLUG
from .storage_v1 import _columns, q, relation

CERT = "product_archive_certificate"
BINDING = "product_archive_certificate_product"
HISTORY = "product_archive_history"
# psycopg adapts Python lists to PostgreSQL arrays by default.  These columns
# are JSONB in the legacy and domain certificate tables, so explicitly encode
# them as JSON before inserting copied rows.  Without this, a certificate with
# product_ids (or material_tags) aborts migration with a jsonb/array mismatch.
JSON_COLUMNS = {"material_tags", "payload", "product_ids"}
SCHEMAS = {slug: schema for slug, _name, schema in DOMAIN_MODULES}
DOMAINS = tuple(slug for slug, _name, _schema in DOMAIN_MODULES)


def installed():
    from django.db import connection
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('pa_identity.product_archive_certificate') IS NOT NULL")
        return bool(cursor.fetchone()[0])


def _json(value):
    if isinstance(value, str):
        return json.loads(value)
    return value


def _column_sql(columns):
    return ",".join(q(column) for column in columns)


def _db_value(column, value):
    if column in JSON_COLUMNS and isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False)
    return value


def _ensure_identity_tables(cursor):
    cursor.execute(f"""CREATE TABLE pa_identity.{q(CERT)} (
        id bigint PRIMARY KEY,
        domain_slug text NOT NULL,
        code text NOT NULL,
        UNIQUE (domain_slug, code)
    )""")
    cursor.execute(f"CREATE INDEX ON pa_identity.{q(CERT)} (code)")
    cursor.execute(f"""CREATE TABLE pa_identity.{q(BINDING)} (
        id bigint PRIMARY KEY,
        domain_slug text NOT NULL
    )""")
    cursor.execute(f"CREATE INDEX ON pa_identity.{q(BINDING)} (domain_slug)")
    cursor.execute(f"CREATE SEQUENCE pa_identity.{q(CERT + '_seq')}" )
    cursor.execute(f"CREATE SEQUENCE pa_identity.{q(BINDING + '_seq')}" )


def _create_domain_tables(cursor, source_cert, source_binding):
    for schema in SCHEMAS.values():
        cursor.execute(f"CREATE TABLE {relation(schema, 'certificate')} (LIKE {source_cert} INCLUDING DEFAULTS INCLUDING GENERATED INCLUDING CONSTRAINTS INCLUDING INDEXES INCLUDING STORAGE)")
        cursor.execute(f"CREATE TABLE {relation(schema, 'certificate_product')} (LIKE {source_binding} INCLUDING DEFAULTS INCLUDING GENERATED INCLUDING CONSTRAINTS INCLUDING INDEXES INCLUDING STORAGE)")
        # The old table's FK points at the public product table.  It must point
        # at this domain's physical product table after the split.
        cursor.execute("SELECT conname FROM pg_constraint WHERE conrelid=%s::regclass AND contype='f'", [relation(schema, 'certificate_product')])
        for constraint, in cursor.fetchall():
            cursor.execute(f"ALTER TABLE {relation(schema, 'certificate_product')} DROP CONSTRAINT {q(constraint)}")
        cursor.execute(
            f"ALTER TABLE {relation(schema, 'certificate')} ALTER COLUMN id SET DEFAULT nextval('pa_identity.{CERT}_seq')"
        )
        cursor.execute(
            f"ALTER TABLE {relation(schema, 'certificate_product')} ALTER COLUMN id SET DEFAULT nextval('pa_identity.{BINDING}_seq')"
        )
        cursor.execute(f"ALTER TABLE {relation(schema, 'certificate_product')} ADD CONSTRAINT certificate_product_domain_certificate_fk FOREIGN KEY (certificate_code) REFERENCES {relation(schema, 'certificate')}(code) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED")
        cursor.execute(f"ALTER TABLE {relation(schema, 'certificate_product')} ADD CONSTRAINT certificate_product_domain_product_fk FOREIGN KEY (product_id) REFERENCES {relation(schema, 'product')}(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED")
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {q(schema + '_certificate_domain_idx')} ON {relation(schema, 'certificate')} (deleted_at, updated_at)")


def _create_identity_triggers(cursor):
    cursor.execute("""CREATE FUNCTION pa_identity.maintain_certificate_identity()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE existing_domain text;
        BEGIN
          IF TG_OP='DELETE' THEN
            IF TG_TABLE_NAME='product_archive_certificate' THEN
              DELETE FROM pa_identity.product_archive_certificate WHERE id=OLD.id AND domain_slug=TG_ARGV[0];
            ELSE
              DELETE FROM pa_identity.product_archive_certificate_product WHERE id=OLD.id AND domain_slug=TG_ARGV[0];
            END IF;
            RETURN OLD;
          END IF;
          IF TG_TABLE_NAME='product_archive_certificate' THEN
            SELECT domain_slug INTO existing_domain FROM pa_identity.product_archive_certificate WHERE id=NEW.id;
            IF existing_domain IS NOT NULL AND existing_domain<>TG_ARGV[0] THEN
              RAISE EXCEPTION 'Certificate identity cannot move between product domains';
            END IF;
            INSERT INTO pa_identity.product_archive_certificate AS registry (id,domain_slug,code)
              VALUES (NEW.id,TG_ARGV[0],NEW.code)
              ON CONFLICT (id) DO UPDATE SET code=EXCLUDED.code
                WHERE registry.domain_slug=EXCLUDED.domain_slug;
          ELSE
            SELECT domain_slug INTO existing_domain FROM pa_identity.product_archive_certificate_product WHERE id=NEW.id;
            IF existing_domain IS NOT NULL AND existing_domain<>TG_ARGV[0] THEN
              RAISE EXCEPTION 'Certificate binding identity cannot move between product domains';
            END IF;
            INSERT INTO pa_identity.product_archive_certificate_product AS registry (id,domain_slug)
              VALUES (NEW.id,TG_ARGV[0])
              ON CONFLICT (id) DO UPDATE SET domain_slug=EXCLUDED.domain_slug
                WHERE registry.domain_slug=EXCLUDED.domain_slug;
          END IF;
          RETURN NEW;
        END $$""")
    for slug, schema in SCHEMAS.items():
        cursor.execute(f"""CREATE TRIGGER maintain_certificate_identity
            AFTER INSERT OR UPDATE OR DELETE ON {relation(schema, 'certificate')}
            FOR EACH ROW EXECUTE FUNCTION pa_identity.maintain_certificate_identity('{slug}')""")
        cursor.execute(f"""CREATE TRIGGER maintain_certificate_binding_identity
            AFTER INSERT OR UPDATE OR DELETE ON {relation(schema, 'certificate_product')}
            FOR EACH ROW EXECUTE FUNCTION pa_identity.maintain_certificate_identity('{slug}')""")


def _create_public_compatibility(cursor, source_cert, source_binding):
    cert_columns = _columns(cursor, source_cert)
    binding_columns = _columns(cursor, source_binding)
    cert_projection = ",".join("i.id" if column == "id" else f"r.{q(column)}" for column in cert_columns)
    binding_projection = ",".join("i.id" if column == "id" else f"r.{q(column)}" for column in binding_columns)
    cursor.execute(f"""CREATE FUNCTION pa_identity.read_certificate(slug text,row_id bigint)
      RETURNS SETOF {source_cert} LANGUAGE plpgsql STABLE ROWS 1 AS $$
      BEGIN RETURN QUERY EXECUTE format('SELECT {_column_sql(cert_columns)} FROM %I.%I WHERE id=$1',pa_identity.schema_for(slug),'{CERT}') USING row_id; END $$""")
    cursor.execute(f"""CREATE FUNCTION pa_identity.read_certificate_binding(slug text,row_id bigint)
      RETURNS SETOF {source_binding} LANGUAGE plpgsql STABLE ROWS 1 AS $$
      BEGIN RETURN QUERY EXECUTE format('SELECT {_column_sql(binding_columns)} FROM %I.%I WHERE id=$1',pa_identity.schema_for(slug),'{BINDING}') USING row_id; END $$""")
    cursor.execute(f"CREATE VIEW public.{q(CERT)} AS SELECT {cert_projection} FROM pa_identity.{q(CERT)} i CROSS JOIN LATERAL pa_identity.read_certificate(i.domain_slug,i.id) r")
    cursor.execute(f"CREATE VIEW public.{q(BINDING)} AS SELECT {binding_projection} FROM pa_identity.{q(BINDING)} i CROSS JOIN LATERAL pa_identity.read_certificate_binding(i.domain_slug,i.id) r")
    cursor.execute(f"""CREATE FUNCTION pa_identity.certificate_write() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE slug text; destination text; data jsonb; ids bigint[]; owners text[]; next_id bigint; columns_sql text; assignments text;
        requested_count bigint; resolved_count bigint; next_domain text;
      BEGIN
        IF TG_OP='INSERT' THEN
          data:=to_jsonb(NEW);
          IF TG_TABLE_NAME='{CERT}' THEN
            SELECT array_agg(DISTINCT p.domain_slug), count(DISTINCT ids.id),
                   count(DISTINCT p.id) INTO owners, requested_count, resolved_count FROM (
              SELECT value::bigint AS id FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(data->'product_ids')='array' THEN data->'product_ids' ELSE '[]'::jsonb END) raw
              UNION SELECT nullif(data->>'owner_product_id','')::bigint WHERE nullif(data->>'owner_product_id','') IS NOT NULL
            ) ids LEFT JOIN pa_identity.product_archive_product p ON p.id=ids.id;
            IF coalesce(requested_count,0)<>coalesce(resolved_count,0) OR coalesce(cardinality(owners),0)<>1 THEN
              RAISE EXCEPTION 'Certificate domain is required, products must exist, and bindings must belong to one domain';
            END IF;
            slug:=owners[1];
            IF NEW.id IS NULL THEN EXECUTE 'SELECT nextval(''pa_identity.{CERT}_seq'')' INTO NEW.id; END IF;
          ELSE
            SELECT domain_slug INTO slug FROM pa_identity.product_archive_product WHERE id=NEW.product_id;
            IF slug IS NULL THEN RAISE EXCEPTION 'Certificate binding product domain is required'; END IF;
            IF NOT EXISTS (SELECT 1 FROM pa_identity.product_archive_certificate WHERE code=NEW.certificate_code AND domain_slug=slug) THEN
              RAISE EXCEPTION 'Certificate does not exist in the product domain';
            END IF;
            IF NEW.id IS NULL THEN EXECUTE 'SELECT nextval(''pa_identity.{BINDING}_seq'')' INTO NEW.id; END IF;
          END IF;
          destination:=pa_identity.schema_for(slug); data:=to_jsonb(NEW);
          -- A view has no column defaults.  Legacy clients that omit the
          -- timestamp fields must still satisfy the physical table's
          -- non-null audit columns (Django normally supplies these in Python).
          IF data->>'created_at' IS NULL THEN data:=jsonb_set(data,'{{created_at}}',to_jsonb(statement_timestamp())); END IF;
          IF data->>'updated_at' IS NULL THEN data:=jsonb_set(data,'{{updated_at}}',to_jsonb(statement_timestamp())); END IF;
          IF TG_TABLE_NAME='{CERT}' THEN
            -- Match Django's blank/default values for legacy callers that
            -- insert through the compatibility view with only a code/name.
            data:=jsonb_set(data,'{{name}}',to_jsonb(coalesce(data->>'name','')));
            data:=jsonb_set(data,'{{material_type}}',to_jsonb(coalesce(data->>'material_type','')));
            data:=jsonb_set(data,'{{product_type}}',to_jsonb(coalesce(data->>'product_type','')));
            data:=jsonb_set(data,'{{material_tags}}',CASE WHEN jsonb_typeof(data->'material_tags')='array' THEN data->'material_tags' ELSE '[]'::jsonb END);
            data:=jsonb_set(data,'{{preview_text}}',to_jsonb(coalesce(data->>'preview_text','')));
            data:=jsonb_set(data,'{{preview_url}}',to_jsonb(coalesce(data->>'preview_url','')));
            data:=jsonb_set(data,'{{expire_date}}',to_jsonb(coalesce(data->>'expire_date','')));
            data:=jsonb_set(data,'{{source}}',to_jsonb(coalesce(data->>'source','')));
            data:=jsonb_set(data,'{{status}}',to_jsonb(coalesce(data->>'status','')));
            data:=jsonb_set(data,'{{payload}}',CASE WHEN jsonb_typeof(data->'payload')='object' THEN data->'payload' ELSE '{{}}'::jsonb END);
            data:=jsonb_set(data,'{{preview_file_name}}',to_jsonb(coalesce(data->>'preview_file_name','')));
            data:=jsonb_set(data,'{{preview_file_type}}',to_jsonb(coalesce(data->>'preview_file_type','')));
            data:=jsonb_set(data,'{{product_ids}}',CASE WHEN jsonb_typeof(data->'product_ids')='array' THEN data->'product_ids' ELSE '[]'::jsonb END);
          ELSE
            data:=jsonb_set(data,'{{is_owner}}',to_jsonb(coalesce((data->>'is_owner')::boolean,false)));
            data:=jsonb_set(data,'{{sort_order}}',to_jsonb(coalesce((data->>'sort_order')::integer,0)));
          END IF;
          SELECT string_agg(format('%I',key),',') INTO columns_sql FROM jsonb_object_keys(data) key;
          EXECUTE format('INSERT INTO %I.%I (%s) SELECT %s FROM jsonb_populate_record(NULL::%I.%I,$1)',destination,TG_TABLE_NAME,columns_sql,columns_sql,destination,TG_TABLE_NAME) USING data;
          RETURN NEW;
        END IF;
        IF TG_TABLE_NAME='{CERT}' THEN
          SELECT domain_slug INTO slug FROM pa_identity.{CERT} WHERE id=OLD.id FOR UPDATE;
        ELSE
          SELECT domain_slug INTO slug FROM pa_identity.{BINDING} WHERE id=OLD.id FOR UPDATE;
        END IF;
        IF slug IS NULL THEN RETURN NULL; END IF;
        destination:=pa_identity.schema_for(slug);
        IF TG_OP='UPDATE' THEN
          IF NEW.id<>OLD.id THEN RAISE EXCEPTION 'Certificate IDs are immutable'; END IF;
          data:=to_jsonb(NEW);
          IF TG_TABLE_NAME='{CERT}' THEN
            SELECT array_agg(DISTINCT p.domain_slug), count(DISTINCT ids.id),
                   count(DISTINCT p.id) INTO owners, requested_count, resolved_count FROM (
              SELECT value::bigint AS id FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(data->'product_ids')='array' THEN data->'product_ids' ELSE '[]'::jsonb END) raw
              UNION SELECT nullif(data->>'owner_product_id','')::bigint WHERE nullif(data->>'owner_product_id','') IS NOT NULL
            ) ids LEFT JOIN pa_identity.product_archive_product p ON p.id=ids.id;
            IF coalesce(requested_count,0)<>coalesce(resolved_count,0)
               OR coalesce(cardinality(owners),0)>1
               OR (cardinality(owners)=1 AND owners[1]<>slug) THEN
              RAISE EXCEPTION 'Certificate bindings must reference existing products in one product domain';
            END IF;
          ELSE
            SELECT domain_slug INTO next_domain FROM pa_identity.product_archive_product WHERE id=NEW.product_id;
            IF next_domain IS NULL OR next_domain<>slug THEN RAISE EXCEPTION 'Certificate binding product cannot cross product domains'; END IF;
            IF NOT EXISTS (SELECT 1 FROM pa_identity.product_archive_certificate WHERE code=NEW.certificate_code AND domain_slug=slug) THEN
              RAISE EXCEPTION 'Certificate binding must remain in its product domain';
            END IF;
          END IF;
          SELECT string_agg(format('%I=(jsonb_populate_record(NULL::%I.%I,$1)).%I',key,destination,TG_TABLE_NAME,key),',') INTO assignments FROM jsonb_object_keys(data) key WHERE key<>'id';
          EXECUTE format('UPDATE %I.%I SET %s WHERE id=$2',destination,TG_TABLE_NAME,assignments) USING data,OLD.id;
          RETURN NEW;
        END IF;
        EXECUTE format('DELETE FROM %I.%I WHERE id=$1',destination,TG_TABLE_NAME) USING OLD.id;
        RETURN OLD;
      END $$""")
    cursor.execute(f"CREATE TRIGGER route_certificate_write INSTEAD OF INSERT OR UPDATE OR DELETE ON public.{q(CERT)} FOR EACH ROW EXECUTE FUNCTION pa_identity.certificate_write()")
    cursor.execute(f"CREATE TRIGGER route_certificate_binding_write INSTEAD OF INSERT OR UPDATE OR DELETE ON public.{q(BINDING)} FOR EACH ROW EXECUTE FUNCTION pa_identity.certificate_write()")


def _certificate_rows(cursor, source_cert, source_binding):
    cert_columns = _columns(cursor, source_cert)
    binding_columns = _columns(cursor, source_binding)
    cursor.execute(f"SELECT {_column_sql(cert_columns)} FROM {source_cert} ORDER BY id")
    cert_rows = [dict(zip(cert_columns, row)) for row in cursor.fetchall()]
    cursor.execute(f"SELECT {_column_sql(binding_columns)} FROM {source_binding} ORDER BY id")
    binding_rows = [dict(zip(binding_columns, row)) for row in cursor.fetchall()]
    return cert_columns, cert_rows, binding_columns, binding_rows


def install(connection):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('pa_identity.product_archive_certificate')")
        if cursor.fetchone()[0] is not None:
            raise RuntimeError("证书产品域存储已经安装，不能重复切换")
        source_cert = relation("public", "certificate")
        source_binding = relation("public", "certificate_product")
        cursor.execute(f"LOCK TABLE {source_cert}, {source_binding} IN ACCESS EXCLUSIVE MODE")
        cert_columns, cert_rows, binding_columns, binding_rows = _certificate_rows(cursor, source_cert, source_binding)
        cursor.execute("SELECT conname FROM pg_constraint WHERE conrelid=%s::regclass AND contype='f'", [source_binding])
        for constraint, in cursor.fetchall():
            cursor.execute(f"ALTER TABLE {source_binding} DROP CONSTRAINT {q(constraint)}")
        cursor.execute(f"ALTER TABLE {source_cert} SET SCHEMA pa_legacy")
        cursor.execute(f"ALTER TABLE {source_binding} SET SCHEMA pa_legacy")
        source_cert = relation("pa_legacy", "certificate")
        source_binding = relation("pa_legacy", "certificate_product")
        _ensure_identity_tables(cursor)
        _create_domain_tables(cursor, source_cert, source_binding)
        cursor.execute(f"SELECT coalesce(max(id),0) FROM {source_cert}")
        next_cert_id = cursor.fetchone()[0] + 1
        cursor.execute(f"SELECT coalesce(max(id),0) FROM {source_binding}")
        next_binding_id = cursor.fetchone()[0] + 1
        product_domain = {}
        cursor.execute("SELECT id,domain_slug FROM pa_identity.product_archive_product")
        product_domain = {int(pk): slug for pk, slug in cursor.fetchall()}
        bindings_by_code = defaultdict(list)
        for row in binding_rows:
            bindings_by_code[str(row['certificate_code'])].append(row)
        domain_by_code = {}
        for row in cert_rows:
            code = str(row['code'])
            domains = {product_domain[int(binding['product_id'])] for binding in bindings_by_code.get(code, []) if int(binding['product_id']) in product_domain}
            owner = row.get('owner_product_id')
            if owner is not None and int(owner) in product_domain:
                domains.add(product_domain[int(owner)])
            # Some older imports persisted product_ids in the certificate JSON
            # but did not create rows in certificate_product. Preserve those
            # associations when choosing the destination domain; otherwise a
            # bound certificate could be incorrectly copied into all domains.
            persisted_ids = _json(row.get('product_ids')) or []
            if isinstance(persisted_ids, (list, tuple)):
                for product_id in persisted_ids:
                    try:
                        product_id = int(product_id)
                    except (TypeError, ValueError):
                        continue
                    if product_id in product_domain:
                        domains.add(product_domain[product_id])
            if not domains:
                domains = set(DOMAINS)
            domain_by_code[code] = domains
            for index, slug in enumerate(sorted(domains, key=DOMAINS.index)):
                schema = SCHEMAS[slug]
                cert = dict(row)
                cert['id'] = row['id'] if index == 0 else next_cert_id
                if index != 0:
                    next_cert_id += 1
                local_bindings = [binding for binding in bindings_by_code.get(code, []) if product_domain.get(int(binding['product_id'])) == slug]
                local_bindings.sort(key=lambda value: (value.get('sort_order', 0), value['id']))
                local_ids = [int(binding['product_id']) for binding in local_bindings]
                # Legacy payloads sometimes recorded productIds/ownerProductId
                # without matching certificate_product rows. Materialize those
                # associations instead of silently dropping them at cutover.
                implicit_ids = []
                if isinstance(persisted_ids, (list, tuple)):
                    for product_id in persisted_ids:
                        try:
                            product_id = int(product_id)
                        except (TypeError, ValueError):
                            continue
                        if product_domain.get(product_id) == slug and product_id not in local_ids and product_id not in implicit_ids:
                            implicit_ids.append(product_id)
                owner_in_domain = owner is not None and product_domain.get(int(owner)) == slug
                if owner_in_domain:
                    owner_value = int(owner)
                    if owner_value not in local_ids and owner_value not in implicit_ids:
                        implicit_ids.insert(0, owner_value)
                local_ids.extend(implicit_ids)
                owner_id = int(owner) if owner_in_domain else (local_ids[0] if local_ids else None)
                cert['product_ids'] = local_ids
                cert['owner_product_id'] = owner_id
                payload = _json(cert.get('payload')) or {}
                payload['productIds'] = local_ids
                payload['ownerProductId'] = owner_id
                cert['payload'] = json.dumps(payload) if isinstance(row.get('payload'), str) else payload
                columns = _column_sql(cert_columns)
                placeholders = ','.join(['%s'] * len(cert_columns))
                cursor.execute(
                    f"INSERT INTO {relation(schema, 'certificate')} ({columns}) VALUES ({placeholders})",
                    [_db_value(column, cert.get(column)) for column in cert_columns],
                )
                cursor.execute("INSERT INTO pa_identity.product_archive_certificate(id,domain_slug,code) VALUES(%s,%s,%s)", [cert['id'], slug, code])
                local_binding_ids = set()
                for binding in local_bindings:
                    bind = dict(binding)
                    bind_columns = _column_sql(binding_columns)
                    cursor.execute(f"INSERT INTO {relation(schema, 'certificate_product')} ({bind_columns}) VALUES ({','.join(['%s'] * len(binding_columns))})", [bind.get(column) for column in binding_columns])
                    cursor.execute("INSERT INTO pa_identity.product_archive_certificate_product(id,domain_slug) VALUES(%s,%s)", [bind['id'], slug])
                    local_binding_ids.add(int(bind['product_id']))
                for sort_order, product_id in enumerate(local_ids):
                    if product_id in local_binding_ids:
                        continue
                    bind = {column: None for column in binding_columns}
                    bind.update({
                        'id': next_binding_id,
                        'created_at': row.get('created_at'),
                        'updated_at': row.get('updated_at'),
                        'certificate_code': code,
                        'product_id': product_id,
                        'is_owner': product_id == owner_id,
                        'sort_order': sort_order,
                    })
                    next_binding_id += 1
                    bind_columns = _column_sql(binding_columns)
                    cursor.execute(f"INSERT INTO {relation(schema, 'certificate_product')} ({bind_columns}) VALUES ({','.join(['%s'] * len(binding_columns))})", [bind.get(column) for column in binding_columns])
                    cursor.execute("INSERT INTO pa_identity.product_archive_certificate_product(id,domain_slug) VALUES(%s,%s)", [bind['id'], slug])
        # Certificate histories are keyed by certificate code in the legacy
        # API.  A bound certificate has one unambiguous owner domain; leave
        # those rows in the already-split history table.  Histories for an
        # unbound certificate remain in the shared history table until a
        # domain-aware history key is supplied, so no id or code is duplicated.
        cursor.execute("SELECT id, target_id FROM pa_shared.product_archive_history WHERE target_type='certificate'")
        for history_id, target_id in cursor.fetchall():
            domains = domain_by_code.get(str(target_id), set())
            if len(domains) != 1:
                continue
            slug = next(iter(domains))
            schema = SCHEMAS[slug]
            # The shared history row has an identity trigger.  Move it in a
            # single data-modifying statement so DELETE removes the `_shared`
            # identity before INSERT recreates it with the destination slug;
            # inserting first would be rejected as an identity move.
            history_columns = _columns(cursor, relation("pa_shared", "history"))
            history_projection = _column_sql(history_columns)
            cursor.execute(
                f"WITH moved AS (DELETE FROM pa_shared.product_archive_history WHERE id=%s RETURNING {history_projection}) "
                f"INSERT INTO {relation(schema, 'history')} ({history_projection}) SELECT {history_projection} FROM moved",
                [history_id],
            )
        cursor.execute(f"SELECT setval('pa_identity.{CERT}_seq',%s,false)", [next_cert_id])
        cursor.execute(f"SELECT setval('pa_identity.{BINDING}_seq',%s,false)", [next_binding_id])
        _create_identity_triggers(cursor)
        _create_public_compatibility(cursor, source_cert, source_binding)
        # Certificate history has a code key, which becomes ambiguous for
        # unbound copies. Keep these rows in pa_shared until the scoped history
        # API supplies an explicit domain-aware target key.
