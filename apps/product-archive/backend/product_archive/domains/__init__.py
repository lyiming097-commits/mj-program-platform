"""Fixed product modules with independent PostgreSQL storage."""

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
BY_SLUG = {slug: (name, schema) for slug, name, schema in DOMAIN_MODULES}
BY_NAME = {name: slug for slug, name, schema in DOMAIN_MODULES}
