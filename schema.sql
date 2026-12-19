CREATE TABLE users (login text PRIMARY KEY, salt bytea, digest bytea);
CREATE TABLE products (id serial PRIMARY KEY, name text, price int CHECK(price > 0));
INSERT INTO products(name,price) VALUES ('Клавиатура',2500),('Мышь',950);
CREATE TABLE orders (
    id serial PRIMARY KEY, login text, request_key text, product int, amount int,
    status text DEFAULT 'PENDING', UNIQUE(login,request_key)
);
-- Повторная доставка события не создаёт вторую оплату или продажу.
CREATE TABLE payments (id int PRIMARY KEY, amount int);
CREATE TABLE sales (id int PRIMARY KEY, login text, amount int);
CREATE TABLE notices (id int PRIMARY KEY, login text);
