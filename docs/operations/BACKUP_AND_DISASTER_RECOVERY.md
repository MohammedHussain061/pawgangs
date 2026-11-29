# Backup and Disaster Recovery Runbook

**Project:** Pawgangs  
**Repository:** `D:\Furrever`  
**Database:** PostgreSQL 15 (asyncpg)  
**Last Updated:** 2026-11-27  

---

## 1. BACKUP STRATEGY

### 1.1 Backup Method
- **Primary:** `pg_dump` with custom format (`-Fc`) for parallel restore support
- **Frequency:** Daily automated (to be configured in production)
- **Retention:** 7 daily + 4 weekly + 12 monthly (to be configured)
- **Storage:** Encrypted off-site object storage (S3-compatible)

### 1.2 Backup Commands

#### Full Database Backup
```bash
# Using docker exec
docker exec furrever-db-1 pg_dump -U postgres -d furever_demo -Fc -f /backup/furever_demo_$(date +%Y%m%d_%H%M%S).dump

# For test database
docker exec furrever-db-1 pg_dump -U postgres -d furever_test -Fc -f /backup/furever_test_$(date +%Y%m%d_%H%M%S).dump
```

#### Schema-Only Backup (for migration verification)
```bash
docker exec furrever-db-1 pg_dump -U postgres -d furever_demo -s -f /backup/furever_demo_schema_$(date +%Y%m%d_%H%M%S).sql
```

### 1.3 Backup Integrity Verification
```bash
# Verify backup file integrity
docker exec furrever-db-1 pg_restore -l /backup/furever_demo_YYYYMMDD_HHMMSS.dump > /dev/null && echo "Backup valid"

# Check backup size
ls -lh /backup/furever_demo_*.dump
```

---

## 2. RESTORE PROCEDURE

### 2.1 Pre-Restore Checklist
- [ ] Identify correct backup file
- [ ] Create new database for restore (never restore over existing)
- [ ] Ensure PostgreSQL service is running
- [ ] Verify backup file integrity

### 2.2 Restore Commands

#### Create New Database
```bash
# Create disposable database for restore verification
docker exec furrever-db-1 psql -U postgres -c "CREATE DATABASE furever_restore_$(date +%Y%m%d_%H%M%S);"
```

#### Restore Database
```bash
# Restore to new database
docker exec furrever-db-1 pg_restore -U postgres -d furever_restore_YYYYMMDD_HHMMSS -j 4 /backup/furever_demo_YYYYMMDD_HHMMSS.dump
```

#### Verify Restore
```bash
# Check table count
docker exec furrever-db-1 psql -U postgres -d furever_restore_YYYYMMDD_HHMMSS -c "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';"

# Check Alembic version
docker exec furrever-db-1 psql -U postgres -d furever_restore_YYYYMMDD_HHMMSS -c "SELECT version_num FROM alembic_version;"

# Check critical data
docker exec furrever-db-1 psql -U postgres -d furever_restore_YYYYMMDD_HHMMSS -c "SELECT count(*) FROM users;"
docker exec furrever-db-1 psql -U postgres -d furever_restore_YYYYMMDD_HHMMSS -c "SELECT count(*) FROM pets;"
docker exec furrever-db-1 psql -U postgres -d furever_restore_YYYYMMDD_HHMMSS -c "SELECT count(*) FROM tags;"
```

### 2.3 Application Connectivity Test
```bash
# Test application can connect to restored database
DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/furever_restore_YYYYMMDD_HHMMSS" python -c "
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text

async def test():
    engine = create_async_engine(DATABASE_URL)
    async with engine.connect() as conn:
        result = await conn.execute(text('SELECT 1'))
        print('Connection OK:', result.scalar())
    await engine.dispose()

asyncio.run(test())
"
```

---

## 3. MEDIA ASSETS BACKUP

### 3.1 Upload Directory Backup
```bash
# Backup uploaded media
tar -czf /backup/uploads_$(date +%Y%m%d_%H%M%S).tar.gz -C /path/to/data uploads/
```

### 3.2 Media Restore
```bash
# Restore uploaded media
tar -xzf /backup/uploads_YYYYMMDD_HHMMSS.tar.gz -C /path/to/data/
```

---

## 4. RECOVERY TARGETS (PROPOSED)

| Metric | Target | Notes |
|---|---|---|
| **RPO** (Recovery Point Objective) | 24 hours | Daily backups |
| **RTO** (Recovery Time Objective) | 4 hours | Includes verification |
| **Backup Verification Frequency** | Weekly | Automated restore test |

---

## 5. FAILURE SCENARIOS

### 5.1 Database Corruption
1. Stop application: `docker compose stop api worker`
2. Create new database from latest backup
3. Verify schema and data
4. Update `DATABASE_URL` if database name changed
5. Restart application

### 5.2 Complete Server Loss
1. Provision new PostgreSQL instance
2. Restore latest backup
3. Provision new Redis instance
4. Deploy application containers
4. Verify all services healthy

### 5.3 Accidental Data Deletion
1. Identify affected tables/records
2. Restore specific tables from backup using `pg_restore --table=table_name`
3. Verify restored data

---

## 6. SECURITY

### 6.1 Backup Encryption
```bash
# Encrypt backup before off-site storage
gpg --cipher-algo AES256 --symmetric /backup/furever_demo_YYYYMMDD_HHMMSS.dump
```

### 6.2 Access Control
- Backup files must not be world-readable
- Only authorized operations personnel can access backup storage
- Backup storage must be in a different availability zone/region

---

## 7. VERIFICATION LOG

| Date | Backup File | Restore Test | Verification Status | Notes |
|---|---|---|---|---|
| 2026-11-28 | `closure.dump` (`pg_dump -Fc`, `98,971` bytes from `furever_e2e_closure`) | `furever_restore_check` (`pg_restore -j 4`, `4.61s`) | **PASS** | Verified `alembic_version=017`, `25` tables, `95` indexes, `1` user / `2` pets / `4` tags / `184` scan events; dropped disposable DB afterwards. |
| 2026-11-28 | `test.dump` (`pg_dump -Fc` from `furever_test`) | `furever_restore_check` (`pg_restore -j 4`, `4.43s`) | **PASS** | Verified SQLAlchemy `asyncpg` app connectivity (`017`, `25` tables); dropped disposable DB afterwards. Local media `./data/uploads` persists across API restarts; LocalStack Community dev S3 is ephemeral without `PERSISTENCE=1` and must use managed S3/R2 in production. |

---

## 8. CONTACTS AND ESCALATION

| Role | Contact |
|---|---|
| Primary DBA | |
| Secondary DBA | |
| Operations Lead | |
| Engineering Lead | |

---

*Runbook version: 1.0*  
*Next review: 2026-12-27*