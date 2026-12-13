-- For a new, empty LOCAL PostgreSQL database only. Never run against production.
BEGIN;

CREATE TABLE expenses_user (
    id bigserial PRIMARY KEY,
    password varchar(128) NOT NULL,
    last_login timestamptz,
    is_superuser boolean NOT NULL DEFAULT false,
    is_staff boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    date_joined timestamptz NOT NULL,
    username varchar(254) NOT NULL UNIQUE,
    first_name varchar(150) NOT NULL,
    last_name varchar(150) NOT NULL,
    email varchar(254) NOT NULL DEFAULT ''
);

CREATE TABLE expenses_family (
    id bigserial PRIMARY KEY,
    name varchar(150) NOT NULL,
    created_at timestamptz NOT NULL
);
CREATE INDEX family_name_idx ON expenses_family (name);

CREATE TABLE expenses_expensecategory (
    id bigserial PRIMARY KEY,
    name varchar(100) NOT NULL UNIQUE,
    reporting_type varchar(10) NOT NULL,
    active boolean NOT NULL DEFAULT true,
    display_order integer NOT NULL DEFAULT 0
);

CREATE TABLE expenses_expensesubcategory (
    id bigserial PRIMARY KEY,
    name varchar(100) NOT NULL,
    active boolean NOT NULL DEFAULT true,
    display_order integer NOT NULL DEFAULT 0,
    category_id bigint NOT NULL REFERENCES expenses_expensecategory(id) ON DELETE RESTRICT,
    CONSTRAINT unique_subcategory_per_category UNIQUE (category_id, name)
);

CREATE TABLE expenses_paymentmode (
    id bigserial PRIMARY KEY,
    name varchar(100) NOT NULL UNIQUE,
    active boolean NOT NULL DEFAULT true,
    display_order integer NOT NULL DEFAULT 0
);

CREATE TABLE expenses_ordercategory (
    id bigserial PRIMARY KEY,
    name varchar(100) NOT NULL UNIQUE,
    active boolean NOT NULL DEFAULT true,
    display_order integer NOT NULL DEFAULT 0
);

CREATE TABLE expenses_familymembership (
    id bigserial PRIMARY KEY,
    role varchar(10) NOT NULL,
    joined_at timestamptz NOT NULL,
    family_id bigint NOT NULL REFERENCES expenses_family(id) ON DELETE CASCADE,
    user_id bigint NOT NULL UNIQUE REFERENCES expenses_user(id) ON DELETE CASCADE,
    CONSTRAINT valid_membership_role CHECK (role IN ('HEAD', 'MEMBER'))
);
CREATE INDEX membership_family_role_idx ON expenses_familymembership (family_id, role);
CREATE UNIQUE INDEX one_head_per_family ON expenses_familymembership (family_id) WHERE role = 'HEAD';

CREATE TABLE expenses_familyjoinrequest (
    id bigserial PRIMARY KEY,
    status varchar(10) NOT NULL DEFAULT 'PENDING',
    requested_at timestamptz NOT NULL,
    decided_at timestamptz,
    decided_by_id bigint REFERENCES expenses_user(id) ON DELETE RESTRICT,
    family_id bigint NOT NULL REFERENCES expenses_family(id) ON DELETE CASCADE,
    user_id bigint NOT NULL REFERENCES expenses_user(id) ON DELETE CASCADE,
    CONSTRAINT valid_join_status CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED'))
);
CREATE INDEX pending_join_idx ON expenses_familyjoinrequest (family_id, status);
CREATE UNIQUE INDEX one_pending_join_per_user ON expenses_familyjoinrequest (user_id) WHERE status = 'PENDING';
CREATE UNIQUE INDEX one_pending_family_request ON expenses_familyjoinrequest (family_id, user_id) WHERE status = 'PENDING';

CREATE TABLE expenses_expense (
    id bigserial PRIMARY KEY,
    amount numeric(12, 2) NOT NULL,
    expense_date date NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    owner_id bigint NOT NULL REFERENCES expenses_user(id) ON DELETE CASCADE,
    category_id bigint NOT NULL REFERENCES expenses_expensecategory(id) ON DELETE RESTRICT,
    subcategory_id bigint REFERENCES expenses_expensesubcategory(id) ON DELETE RESTRICT,
    order_category_id bigint REFERENCES expenses_ordercategory(id) ON DELETE RESTRICT,
    payment_mode_id bigint REFERENCES expenses_paymentmode(id) ON DELETE RESTRICT,
    CONSTRAINT positive_expense_amount CHECK (amount > 0)
);
CREATE INDEX expense_owner_date_idx ON expenses_expense (owner_id, expense_date);
CREATE INDEX expense_category_date_idx ON expenses_expense (category_id, expense_date);

COMMIT;
