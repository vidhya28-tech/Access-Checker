# Access-Checker Database Setup Guide (MySQL 8.0 on Windows 11)

## 1. Prerequisites
- MySQL Server 8.0 installed and running on `127.0.0.1:3306`.
- A MySQL user with privileges to create databases and tables (`access_checker` and `access_checker_test`).

## 2. Create Databases and Dedicated User
Open a PowerShell terminal and connect to MySQL as an administrator (e.g., `root`), then run:

```sql
CREATE DATABASE IF NOT EXISTS access_checker
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE DATABASE IF NOT EXISTS access_checker_test
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'access_checker_user'@'localhost'
  IDENTIFIED BY 'YourStrongPasswordHere';

CREATE USER IF NOT EXISTS 'access_checker_user'@'127.0.0.1'
  IDENTIFIED BY 'YourStrongPasswordHere';

GRANT ALL PRIVILEGES ON access_checker.* TO 'access_checker_user'@'localhost';
GRANT ALL PRIVILEGES ON access_checker.* TO 'access_checker_user'@'127.0.0.1';
GRANT ALL PRIVILEGES ON access_checker_test.* TO 'access_checker_user'@'localhost';
GRANT ALL PRIVILEGES ON access_checker_test.* TO 'access_checker_user'@'127.0.0.1';
FLUSH PRIVILEGES;
```

## 3. Configure `.env`
Copy `.env.example` to `.env` inside `Access-Checker/` and set `DB_USER`, `DB_PASSWORD`, `DB_NAME=access_checker`, `TEST_DB_USER`, `TEST_DB_PASSWORD`, `TEST_DB_NAME=access_checker_test`, and a long random `SECRET_KEY`.

## 4. Load Schema and Reference Seed Data
From inside `Access-Checker/`:

```powershell
Get-Content .\database\schema.sql | mysql -u access_checker_user -p access_checker
Get-Content .\database\seed.sql | mysql -u access_checker_user -p access_checker
```

Or using the included Python initializer (uses `.env` credentials safely, never drops existing databases):

```powershell
python .\scripts\init_db.py
```

## 5. Create Initial Admin Account
Create an admin user safely without hardcoding credentials in SQL:

```powershell
python .\scripts\create_admin.py --email admin@example.org --name "Platform Admin"
```
You will be prompted securely for the password.

## 6. Test Database Setup
Never run destructive tests against `access_checker`. Configure `TEST_DB_NAME=access_checker_test` in `.env` and load the schema into `access_checker_test`:

```powershell
Get-Content .\database\schema.sql | mysql -u access_checker_user -p access_checker_test
Get-Content .\database\seed.sql | mysql -u access_checker_user -p access_checker_test
```
