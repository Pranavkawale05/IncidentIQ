CREATE TABLE demo_inventory (
    sku text PRIMARY KEY,
    quantity integer NOT NULL CHECK (quantity >= 0)
);

INSERT INTO demo_inventory VALUES ('demo-widget', 100);
