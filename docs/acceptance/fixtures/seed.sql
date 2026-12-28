-- Acceptance-only catalog fixture: the sources and attributes the watch editor needs so a fresh
-- database can drive the create/edit surface through the SPA. Idempotent via INSERT IGNORE.
INSERT IGNORE INTO source (slug, name, platform, created_at) VALUES
    ('sydra', 'Sydra', 'nuvemshop', NOW(6)),
    ('muffato', 'Muffato', 'vtex', NOW(6)),
    ('festval', 'Festval', 'vtex', NOW(6)),
    ('una', 'UNA', 'pipeimob', NOW(6)),
    ('chavesnamao', 'Chaves na Mão', 'chavesnamao', NOW(6));

INSERT IGNORE INTO attribute (code, label, value_type, unit) VALUES
    ('price', 'Price', 'money', 'BRL'),
    ('list_price', 'List price', 'money', 'BRL'),
    ('area', 'Private area', 'area', 'm2'),
    ('rooms', 'Rooms', 'integer', NULL),
    ('neighbourhood', 'Neighbourhood', 'enum', NULL),
    ('category', 'Category', 'enum', NULL),
    ('unit', 'Unit', 'enum', NULL);
