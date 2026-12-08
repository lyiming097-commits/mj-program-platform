"""Versioned, transactional physical split; used by migration 0095.

Each domain owns ordinary PostgreSQL tables. Public compatibility views resolve
stable IDs through small identity tables; they contain no product payloads.
The source tables are retained in pa_legacy solely for cutover verification.
"""
import json
# Freeze the migration's domain map. Runtime additions must not rewrite history.
DOMAIN_MODULES = (
    ('self-equipment', '自制设备', 'pa_self_equipment'),
    ('self-furniture', '自制家具', 'pa_self_furniture'),
    ('partner-equipment', '合作设备', 'pa_partner_equipment'),
    ('partner-furniture', '合作家具', 'pa_partner_furniture'),
    ('supporting-projects', '配套工程', 'pa_supporting_projects'),
    ('classroom-cables', '教室线材', 'pa_classroom_cables'),
    ('software', '自有软件', 'pa_software'),
    ('services', '服务产品', 'pa_services'),
)
BY_NAME = {name: slug for slug, name, _ in DOMAIN_MODULES}
BY_SLUG = {slug: (name, schema) for slug, name, schema in DOMAIN_MODULES}
UNIQUE_IDENTIFIERS = {'product': 'kingdee_code', 'category': 'key', 'product_parameter': 'code'}

PREFIX = 'product_archive_'
OWNED = (
    'category', 'product', 'product_optional_group', 'product_optional_item',
    'product_parameter', 'price_modification', 'price_submission', 'price_release',
    'price_change_flow', 'price_change_approval', 'price_change_product',
    'price_change_publication', 'bom_price_change', 'bom_price_change_note',
    'bom_price_read_state', 'history',
)
CONFIG = (
    'category_tree', 'field_definition', 'domain_field_config',
    'field_permission_group', 'configuration_revision', 'price_factor_default',
    'price_review_preference', 'product_list_preference', 'price_workflow_settings',
    'price_change_settings',
)
PARENTS = {
    'product_optional_group': ('product', 'product_id'),
    'product_optional_item': ('product_optional_group', 'group_id'),
    'product_parameter': ('product', 'product_id'),
    'price_modification': ('product', 'product_id'),
    'price_submission': ('product', 'product_id'),
    'price_change_approval': ('price_change_flow', 'flow_id'),
    'price_change_product': ('product', 'product_id'),
    'price_change_publication': ('product', 'product_id'),
    'bom_price_change': ('product', 'product_id'),
    'bom_price_change_note': ('bom_price_change', 'change_id'),
    'bom_price_read_state': ('product', 'product_id'),
}


def q(value):
    return '"' + value.replace('"', '""') + '"'


def relation(schema, name):
    return f'{q(schema)}.{q(PREFIX + name)}'


def _records(cursor, name, schema='public'):
    cursor.execute(f'SELECT to_jsonb(t) FROM {relation(schema, name)} t ORDER BY id')
    return [row[0] if isinstance(row[0], dict) else json.loads(row[0]) for row in cursor.fetchall()]


def _owners(records):
    owners = {name: {} for name in OWNED}
    categories = {row['id']: row for row in records['category']}
    def root(row):
        seen = set()
        while row.get('parent_id'):
            if row['id'] in seen:
                raise RuntimeError('分类树存在循环，停止分表')
            seen.add(row['id'])
            row = categories[row['parent_id']]
        return row['name']
    for row in records['category']:
        name = root(row)
        if name not in BY_NAME and name != '默认分类':
            raise RuntimeError(f'存在未定义产品域：{name}')
        owners['category'][row['id']] = BY_NAME.get(name)  # Retired empty fallback is not live.
    for row in records['product']:
        name = row['product_domain']
        if name not in BY_NAME:
            raise RuntimeError(f'产品 {row["id"]} 尚未归入固定产品域：{name!r}')
        slug = BY_NAME[name]
        if row.get('category_node_id') and owners['category'].get(row['category_node_id']) != slug:
            raise RuntimeError(f'产品 {row["id"]} 的分类归属不一致')
        owners['product'][row['id']] = slug
    for row in records['price_change_flow']:
        slugs = {owners['product'].get(int(item.get('productId') or item.get('id') or 0))
                 for item in row['products']}
        slugs.discard(None)
        if len(slugs) != 1:
            raise RuntimeError(f'价格流程 {row["id"]} 无法归入单一产品域，需先处理该流程')
        owners['price_change_flow'][row['id']] = slugs.pop()
    for name in OWNED:
        if name in PARENTS:
            parent, column = PARENTS[name]
            for row in records[name]:
                value = row.get(column)
                slug = owners[parent].get(value)
                if not slug and value is not None:
                    raise RuntimeError(f'{name}:{row["id"]} 的父记录 {value} 缺失')
                owners[name][row['id']] = slug or '_shared'
    for row in records['product_optional_item']:
        if owners['product_optional_item'][row['id']] != owners['product'].get(row['option_product_id']):
            raise RuntimeError(f'选配关联 {row["id"]} 跨产品域，需先确认该选配归属')
    for row in records['price_release']:
        slug = BY_NAME.get(row['product_domain'])
        if not slug:
            raise RuntimeError(f'价格发布 {row["id"]} 未归入固定产品域')
        owners['price_release'][row['id']] = slug
    parameter_codes = {row['code']: owners['product_parameter'][row['id']] for row in records['product_parameter']}
    for row in records['history']:
        target = str(row.get('target_id') or '')
        kind = row.get('target_type')
        slug = None
        if kind in ('product', 'priceChangeFlow') and target.isdigit():
            slug = owners['product' if kind == 'product' else 'price_change_flow'].get(int(target))
        elif kind == 'parameter':
            slug = parameter_codes.get(target)
        owners['history'][row['id']] = slug or '_shared'
    return owners


def _columns(cursor, table):
    cursor.execute('SELECT attname FROM pg_attribute WHERE attrelid=%s::regclass AND attnum>0 AND NOT attisdropped ORDER BY attnum', [table])
    return [row[0] for row in cursor.fetchall()]


def install(connection):
    if connection.vendor != 'postgresql':
        # Legacy SQLite unit tests still exercise the original business services.
        # Domain storage and its migration are verified against real PostgreSQL.
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('pa_identity.module_state')")
        if cursor.fetchone()[0]:
            raise RuntimeError('产品域存储已经安装，不能重复切换')
        # Lock the complete source graph, including shared inbound relations.
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'product_archive_%' ORDER BY tablename")
        source_tables = [row[0] for row in cursor.fetchall()]
        cursor.execute('LOCK TABLE ' + ', '.join('public.' + q(t) for t in source_tables) + ' IN ACCESS EXCLUSIVE MODE')
        records = {name: _records(cursor, name) for name in OWNED}
        existing_roots = {r['name'] for r in records['category'] if r['parent_id'] is None}
        for slug, name, schema in DOMAIN_MODULES:
            if name not in existing_roots:
                cursor.execute(f'INSERT INTO {relation("public", "category")} (key,name,level,sort_order,introduction_media,created_at,updated_at) VALUES (%s,%s,1,%s,%s,now(),now())',
                               ['DOMAIN-' + slug, name, list(BY_SLUG).index(slug), '{}'])
        records['category'] = _records(cursor, 'category')
        owners = _owners(records)
        cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        cursor.execute("SELECT conrelid::regclass::text, conname, confrelid::regclass::text, pg_get_constraintdef(oid) FROM pg_constraint WHERE contype='f' AND connamespace='public'::regnamespace")
        foreign_keys = cursor.fetchall()
        for schema in ['pa_identity', 'pa_legacy', 'pa_shared', *[r[2] for r in DOMAIN_MODULES]]:
            cursor.execute(f'CREATE SCHEMA {q(schema)}')
        cursor.execute('CREATE TABLE pa_identity.module_state (version integer PRIMARY KEY, installed_at timestamptz NOT NULL DEFAULT now())')
        cursor.execute('CREATE TABLE pa_identity.migration_counts (table_name text PRIMARY KEY, source_count bigint NOT NULL, live_count bigint NOT NULL, retired_count bigint NOT NULL)')
        # Shared tables retain their data, but their references point to stable IDs.
        for source, constraint, target, definition in foreign_keys:
            if target.removeprefix('public.') in {PREFIX + n for n in OWNED}:
                cursor.execute(f'ALTER TABLE public.{q(source.removeprefix("public."))} DROP CONSTRAINT {q(constraint)}')
        for name in OWNED:
            cursor.execute(f'ALTER TABLE {relation("public", name)} SET SCHEMA pa_legacy')
            identifier = UNIQUE_IDENTIFIERS.get(name)
            extra = f', {q(identifier)} text UNIQUE' if identifier else ''
            cursor.execute(f'CREATE TABLE {relation("pa_identity", name)} (id bigint PRIMARY KEY, domain_slug text NOT NULL{extra})')
            cursor.execute(f'CREATE INDEX ON {relation("pa_identity", name)} (domain_slug)')
            cursor.execute(f'CREATE SEQUENCE pa_identity.{q(PREFIX + name + "_seq")}')
            max_id = max((r['id'] for r in records[name]), default=0)
            cursor.execute('SELECT setval(%s::regclass,%s,false)', [f'pa_identity.{PREFIX}{name}_seq', max_id + 1])
        schemas = [(slug, schema) for slug, _, schema in DOMAIN_MODULES] + [('_shared', 'pa_shared')]
        for slug, schema in schemas:
            for name in OWNED:
                target = relation(schema, name)
                cursor.execute(f'CREATE TABLE {target} (LIKE {relation("pa_legacy", name)} INCLUDING DEFAULTS INCLUDING GENERATED INCLUDING CONSTRAINTS INCLUDING INDEXES INCLUDING STORAGE)')
                cursor.execute(f"ALTER TABLE {target} ALTER COLUMN id SET DEFAULT nextval('pa_identity.{PREFIX}{name}_seq')")
                ids = [pk for pk, owner in owners[name].items() if owner == slug]
                if ids:
                    cursor.execute(f'INSERT INTO {target} SELECT * FROM {relation("pa_legacy", name)} WHERE id=ANY(%s)', [ids])
                    identifier = UNIQUE_IDENTIFIERS.get(name)
                    extra_columns = extra_select = ',' + q(identifier) if identifier else ''
                    cursor.execute(f'INSERT INTO {relation("pa_identity", name)} (id,domain_slug{extra_columns}) SELECT id,%s{extra_select} FROM {target}', [slug])
                if slug != '_shared' and name in ('product', 'price_release'):
                    cursor.execute(f'ALTER TABLE {target} ADD CONSTRAINT domain_ownership CHECK (product_domain=%s)', [BY_SLUG[slug][0]])
            if slug != '_shared':
                for name in CONFIG:
                    target = relation(schema, name)
                    cursor.execute(f'CREATE TABLE {target} (LIKE {relation("public", name)} INCLUDING DEFAULTS INCLUDING GENERATED INCLUDING CONSTRAINTS INCLUDING INDEXES INCLUDING STORAGE)')
                    cursor.execute(f'INSERT INTO {target} SELECT * FROM {relation("public", name)}')
                    cursor.execute(f'CREATE SEQUENCE {q(schema)}.{q(PREFIX + name + "_seq")}')
                    cursor.execute(f"ALTER TABLE {target} ALTER COLUMN id SET DEFAULT nextval('{schema}.{PREFIX}{name}_seq')")
                    cursor.execute(f'SELECT setval(%s::regclass,coalesce(max(id),0)+1,false) FROM {target}', [f'{schema}.{PREFIX}{name}_seq'])
                # Serialized trees are obsolete; the relational tree is authoritative.
                cursor.execute(f'DELETE FROM {relation(schema, "category_tree")}')
        # Restore foreign keys onto the independent storage graph.
        for source, constraint, target, definition in foreign_keys:
            source = source.removeprefix('public.')
            target = target.removeprefix('public.')
            short_source = source.removeprefix(PREFIX)
            short_target = target.removeprefix(PREFIX)
            if short_source in OWNED:
                for slug, schema in schemas:
                    target_schema = schema if short_target in OWNED else 'public'
                    if slug == '_shared' and short_target in OWNED:
                        target_schema = 'pa_identity'
                    rewritten = definition.replace('REFERENCES ' + target + '(', f'REFERENCES {q(target_schema)}.{q(target)}(')
                    rewritten = rewritten.replace('REFERENCES public.' + target + '(', f'REFERENCES {q(target_schema)}.{q(target)}(')
                    cursor.execute(f'ALTER TABLE {q(schema)}.{q(source)} ADD CONSTRAINT {q(constraint)} {rewritten}')
            elif short_target in OWNED:
                rewritten = definition.replace('REFERENCES ' + target + '(', f'REFERENCES pa_identity.{q(target)}(')
                rewritten = rewritten.replace('REFERENCES public.' + target + '(', f'REFERENCES pa_identity.{q(target)}(')
                cursor.execute(f'ALTER TABLE public.{q(source)} ADD CONSTRAINT {q(constraint)} {rewritten}')
        cursor.execute('SET CONSTRAINTS ALL DEFERRED')
        _create_functions(cursor)
        for name in OWNED:
            _create_compatibility(cursor, name)
            for slug, schema in schemas:
                cursor.execute(f"CREATE TRIGGER maintain_identity AFTER INSERT OR UPDATE OR DELETE ON {relation(schema,name)} FOR EACH ROW EXECUTE FUNCTION pa_identity.maintain_identity('{slug}')")
            live = sum(1 for owner in owners[name].values() if owner is not None)
            cursor.execute('INSERT INTO pa_identity.migration_counts VALUES (%s,%s,%s,%s)', [PREFIX+name, len(records[name]), live, len(records[name])-live])
        for slug, domain, schema in DOMAIN_MODULES:
            cursor.execute(f"CREATE TRIGGER fixed_domain_root BEFORE INSERT OR UPDATE OR DELETE ON {relation(schema, 'category')} FOR EACH ROW EXECUTE FUNCTION pa_identity.guard_root('{domain}')")
            cursor.execute(f"CREATE TRIGGER flow_domain_products BEFORE INSERT OR UPDATE ON {relation(schema, 'price_change_flow')} FOR EACH ROW EXECUTE FUNCTION pa_identity.guard_flow('{slug}')")
            # These legacy integer references were not declared as ORM foreign keys.
            for name in ('price_change_product', 'price_change_publication'):
                cursor.execute(f'ALTER TABLE {relation(schema, name)} ADD CONSTRAINT domain_product_reference FOREIGN KEY (product_id) REFERENCES {relation(schema, "product")}(id) DEFERRABLE INITIALLY DEFERRED')
        cursor.execute('INSERT INTO pa_identity.module_state(version) VALUES (1)')


def _create_functions(cursor):
    mapping = {slug: schema for slug, _, schema in DOMAIN_MODULES}
    mapping['_shared'] = 'pa_shared'
    cursor.execute("CREATE FUNCTION pa_identity.schema_for(slug text) RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$ SELECT (%s::jsonb)->>slug $$", [json.dumps(mapping)])
    cursor.execute("CREATE FUNCTION pa_identity.slug_for(domain_name text) RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$ SELECT (%s::jsonb)->>domain_name $$", [json.dumps(BY_NAME, ensure_ascii=False)])
    cursor.execute('''CREATE FUNCTION pa_identity.maintain_identity() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE found_slug text; identifier text; identifier_value text;
    BEGIN
      IF TG_OP='DELETE' THEN
        EXECUTE format('DELETE FROM pa_identity.%I WHERE id=$1 AND domain_slug=$2',TG_TABLE_NAME) USING OLD.id,TG_ARGV[0];
        RETURN OLD;
      END IF;
      EXECUTE format('SELECT domain_slug FROM pa_identity.%I WHERE id=$1 FOR UPDATE',TG_TABLE_NAME) INTO found_slug USING NEW.id;
      IF found_slug IS NOT NULL AND found_slug<>TG_ARGV[0] THEN RAISE EXCEPTION 'Product module identity cannot move between domains'; END IF;
      identifier := CASE TG_TABLE_NAME WHEN 'product_archive_product' THEN 'kingdee_code' WHEN 'product_archive_category' THEN 'key' WHEN 'product_archive_product_parameter' THEN 'code' END;
      IF identifier IS NOT NULL THEN
        identifier_value := to_jsonb(NEW)->>identifier;
        EXECUTE format('INSERT INTO pa_identity.%I AS registry(id,domain_slug,%I) VALUES($1,$2,$3) ON CONFLICT(id) DO UPDATE SET %I=excluded.%I WHERE registry.domain_slug=excluded.domain_slug RETURNING domain_slug',TG_TABLE_NAME,identifier,identifier,identifier) INTO found_slug USING NEW.id,TG_ARGV[0],identifier_value;
      ELSE
        EXECUTE format('INSERT INTO pa_identity.%I AS registry(id,domain_slug) VALUES($1,$2) ON CONFLICT(id) DO UPDATE SET domain_slug=excluded.domain_slug WHERE registry.domain_slug=excluded.domain_slug RETURNING domain_slug',TG_TABLE_NAME) INTO found_slug USING NEW.id,TG_ARGV[0];
      END IF;
      IF found_slug IS NULL THEN RAISE EXCEPTION 'Product module identity cannot move between domains'; END IF;
      RETURN NEW;
    END $$''')
    parents = {PREFIX + name: [PREFIX + parent, column] for name, (parent,column) in PARENTS.items()}
    cursor.execute('''CREATE FUNCTION pa_identity.resolve_owner(table_name text, data jsonb) RETURNS text LANGUAGE plpgsql AS $$
    DECLARE slug text; parent_info jsonb; product_row jsonb; found_slug text;
    BEGIN
      slug := nullif(current_setting('mj.product_domain',true),'');
      IF slug IS NOT NULL THEN RETURN slug; END IF;
      IF table_name IN ('product_archive_product','product_archive_price_release') THEN
        slug := pa_identity.slug_for(data->>'product_domain');
      ELSIF table_name='product_archive_category' THEN
        IF data->>'parent_id' IS NULL THEN slug:=pa_identity.slug_for(data->>'name');
        ELSE SELECT domain_slug INTO slug FROM pa_identity.product_archive_category WHERE id=(data->>'parent_id')::bigint; END IF;
      ELSIF table_name='product_archive_price_change_flow' THEN
        FOR product_row IN SELECT * FROM jsonb_array_elements(data->'products') LOOP
          SELECT domain_slug INTO found_slug FROM pa_identity.product_archive_product WHERE id=coalesce(product_row->>'productId',product_row->>'id')::bigint;
          IF found_slug IS NULL OR (slug IS NOT NULL AND found_slug<>slug) THEN RAISE EXCEPTION 'A price flow must belong to one product domain'; END IF;
          slug:=found_slug;
        END LOOP;
      ELSIF table_name='product_archive_history' THEN
        IF data->>'target_type'='product' AND data->>'target_id' ~ '^[0-9]+$' THEN
          SELECT domain_slug INTO slug FROM pa_identity.product_archive_product WHERE id=(data->>'target_id')::bigint;
        ELSIF data->>'target_type'='priceChangeFlow' AND data->>'target_id' ~ '^[0-9]+$' THEN
          SELECT domain_slug INTO slug FROM pa_identity.product_archive_price_change_flow WHERE id=(data->>'target_id')::bigint;
        ELSIF data->>'target_type'='parameter' THEN
          SELECT domain_slug INTO slug FROM pa_identity.product_archive_product_parameter WHERE code=data->>'target_id';
        END IF;
        slug:=coalesce(slug,'_shared');
      ELSE
        parent_info:=%s::jsonb->table_name;
        IF parent_info IS NOT NULL AND data->>(parent_info->>1) IS NOT NULL THEN
          EXECUTE format('SELECT domain_slug FROM pa_identity.%%I WHERE id=$1',parent_info->>0) INTO slug USING (data->>(parent_info->>1))::bigint;
        ELSIF table_name='product_archive_product_parameter' THEN slug:='_shared';
        END IF;
      END IF;
      IF slug IS NULL THEN RAISE EXCEPTION 'Cannot resolve product domain for %%',table_name; END IF;
      RETURN slug;
    END $$''', [json.dumps(parents)])
    cursor.execute('''CREATE FUNCTION pa_identity.route_compatibility_write() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE slug text; destination text; data jsonb; assignments text; columns_sql text; next_slug text;
    BEGIN
      IF TG_OP='INSERT' THEN
        data:=to_jsonb(NEW);
        slug:=pa_identity.resolve_owner(TG_TABLE_NAME,data);
        IF NEW.id IS NULL THEN EXECUTE format('SELECT nextval(%L)', 'pa_identity.'||TG_TABLE_NAME||'_seq') INTO NEW.id; END IF;
        data:=to_jsonb(NEW);
      ELSE
        EXECUTE format('SELECT domain_slug FROM pa_identity.%I WHERE id=$1 FOR UPDATE',TG_TABLE_NAME) INTO slug USING OLD.id;
        IF slug IS NULL THEN RETURN NULL; END IF;
        IF TG_OP='UPDATE' THEN
          IF NEW.id<>OLD.id THEN RAISE EXCEPTION 'Product module IDs are immutable'; END IF;
          data:=to_jsonb(NEW);
        END IF;
      END IF;
      destination:=pa_identity.schema_for(slug);
      IF destination IS NULL THEN RAISE EXCEPTION 'Unknown product module'; END IF;
      IF TG_OP='INSERT' THEN
        SELECT string_agg(format('%I',key),',') INTO columns_sql FROM jsonb_object_keys(data) key;
        EXECUTE format('INSERT INTO %I.%I (%s) SELECT %s FROM jsonb_populate_record(NULL::%I.%I,$1) RETURNING %s',destination,TG_TABLE_NAME,columns_sql,columns_sql,destination,TG_TABLE_NAME, TG_ARGV[0]) INTO NEW USING data;
        RETURN NEW;
      ELSIF TG_OP='UPDATE' THEN
        -- Shared parameter management may bind an unbound copy or rebind it to
        -- another authorized product. Keep its code and ID while moving storage.
        IF TG_TABLE_NAME='product_archive_product_parameter' AND data->>'product_id' IS NOT NULL THEN
          SELECT domain_slug INTO next_slug FROM pa_identity.product_archive_product WHERE id=(data->>'product_id')::bigint;
          IF next_slug IS NOT NULL AND next_slug<>slug THEN
            EXECUTE format('DELETE FROM %I.%I WHERE id=$1',destination,TG_TABLE_NAME) USING OLD.id;
            destination:=pa_identity.schema_for(next_slug);
            SELECT string_agg(format('%I',key),',') INTO columns_sql FROM jsonb_object_keys(data) key;
            EXECUTE format('INSERT INTO %I.%I (%s) SELECT %s FROM jsonb_populate_record(NULL::%I.%I,$1) RETURNING %s',destination,TG_TABLE_NAME,columns_sql,columns_sql,destination,TG_TABLE_NAME,TG_ARGV[0]) INTO NEW USING data;
            RETURN NEW;
          END IF;
        END IF;
        SELECT string_agg(format('%I=(jsonb_populate_record(NULL::%I.%I,$1)).%I',key,destination,TG_TABLE_NAME,key),',') INTO assignments FROM jsonb_object_keys(data) key WHERE key<>'id';
        EXECUTE format('UPDATE %I.%I SET %s WHERE id=$2 RETURNING %s',destination,TG_TABLE_NAME,assignments,TG_ARGV[0]) INTO NEW USING data,OLD.id;
        RETURN NEW;
      ELSE
        EXECUTE format('DELETE FROM %I.%I WHERE id=$1',destination,TG_TABLE_NAME) USING OLD.id;
        RETURN OLD;
      END IF;
    END $$''')
    cursor.execute('''CREATE FUNCTION pa_identity.guard_root() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP='DELETE' THEN
        IF OLD.parent_id IS NULL THEN RAISE EXCEPTION 'Fixed product domain cannot be deleted'; END IF;
        RETURN OLD;
      END IF;
      IF TG_OP='INSERT' AND NEW.parent_id IS NULL THEN RAISE EXCEPTION 'Cannot add a product domain'; END IF;
      IF TG_OP='UPDATE' AND (OLD.parent_id IS NULL OR NEW.parent_id IS NULL) AND
        (NEW.parent_id IS DISTINCT FROM OLD.parent_id OR NEW.name<>TG_ARGV[0] OR NEW.key<>OLD.key OR NEW.id<>OLD.id OR NEW.level<>1)
        THEN RAISE EXCEPTION 'Fixed product domain cannot be changed'; END IF;
      RETURN NEW;
    END $$''')
    cursor.execute('''CREATE FUNCTION pa_identity.guard_flow() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE product_row jsonb; slug text;
    BEGIN
      FOR product_row IN SELECT * FROM jsonb_array_elements(NEW.products) LOOP
        SELECT domain_slug INTO slug FROM pa_identity.product_archive_product WHERE id=coalesce(product_row->>'productId',product_row->>'id')::bigint;
        IF slug IS DISTINCT FROM TG_ARGV[0] THEN RAISE EXCEPTION 'A price flow must belong to one product domain'; END IF;
      END LOOP;
      RETURN NEW;
    END $$''')


def _create_compatibility(cursor, name):
    table = PREFIX + name
    columns = _columns(cursor, relation('pa_legacy', name))
    column_sql = ','.join(q(column) for column in columns)
    # A lateral function over an ordinary identity table remains row-lockable.
    # Unlike a UNION view, SELECT FOR UPDATE continues to work for old callers.
    cursor.execute(f'''CREATE FUNCTION pa_identity.{q('read_'+name)}(slug text,row_id bigint)
      RETURNS SETOF {relation('pa_legacy',name)} LANGUAGE plpgsql STABLE ROWS 1 AS $$
      BEGIN RETURN QUERY EXECUTE format('SELECT {column_sql} FROM %I.%I WHERE id=$1',pa_identity.schema_for(slug),'{table}') USING row_id; END $$''')
    projection = ','.join('identity.id' if column == 'id' else f'data.{q(column)}' for column in columns)
    cursor.execute(f'CREATE VIEW {relation("public",name)} AS SELECT {projection} FROM {relation("pa_identity",name)} identity CROSS JOIN LATERAL pa_identity.{q("read_"+name)}(identity.domain_slug,identity.id) data')
    cursor.execute(f'CREATE TRIGGER route_write INSTEAD OF INSERT OR UPDATE OR DELETE ON {relation("public",name)} FOR EACH ROW EXECUTE FUNCTION pa_identity.route_compatibility_write(\'{column_sql}\')')
