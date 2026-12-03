
-- Table 1: User
-- Raw SQL CRUD operations on User

-- CREATE: register a new pet owner account.
INSERT INTO User (
    first_name,
    last_name,
    email,
    password_hash,
    phone,
    role
)
VALUES (
    'Deniz',
    'Yilmaz',
    'deniz.yilmaz@example.com',
    'REPLACE_WITH_GENERATED_HASH',
    '05550000123',
    'owner'
);

-- READ: retrieve the user's account information.
SELECT
    user_id,
    first_name,
    last_name,
    email,
    phone,
    role,
    is_active,
    created_at
FROM User
WHERE email = 'deniz.yilmaz@example.com';

-- UPDATE: update the user's account information.
UPDATE User
SET last_name = 'Kaya',
    phone = '05550000456'
WHERE email = 'deniz.yilmaz@example.com';
