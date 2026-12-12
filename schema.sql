-- Samba Admin Console: MySQL schema
-- Created by install.sh with:  sudo mysql < database/schema.sql

CREATE TABLE IF NOT EXISTS users (
    username   VARCHAR(31) NOT NULL PRIMARY KEY,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS shares (
    name       VARCHAR(32) NOT NULL PRIMARY KEY,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Feature 1: who may open which share (read or write)
CREATE TABLE IF NOT EXISTS share_access (
    share_name VARCHAR(32) NOT NULL,
    username   VARCHAR(31) NOT NULL,
    level      ENUM('read','write') NOT NULL,
    PRIMARY KEY (share_name, username),
    FOREIGN KEY (share_name) REFERENCES shares(name) ON DELETE CASCADE,
    FOREIGN KEY (username)   REFERENCES users(username) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Feature 3: configured limits (in KB, 0 = no limit)
CREATE TABLE IF NOT EXISTS quotas (
    username VARCHAR(31) NOT NULL PRIMARY KEY,
    soft_kb  BIGINT NOT NULL DEFAULT 0,
    hard_kb  BIGINT NOT NULL DEFAULT 0,
    FOREIGN KEY (username) REFERENCES users(username) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Backup schedule (Feature 2) and IP rules (Feature 5), stored as small JSON documents
CREATE TABLE IF NOT EXISTS settings (
    name  VARCHAR(40) NOT NULL PRIMARY KEY,
    value LONGTEXT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Feature 2: history of backups and restores
CREATE TABLE IF NOT EXISTS backup_log (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    name       VARCHAR(32) NOT NULL,
    size_kb    BIGINT NOT NULL DEFAULT 0,
    action     ENUM('backup','restore') NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Feature 4: file events imported from the Samba audit log (kept even after log rotation)
CREATE TABLE IF NOT EXISTS audit_events (
    id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    line_hash  CHAR(40) NOT NULL UNIQUE,
    event_time DATETIME NOT NULL,
    username   VARCHAR(31) NOT NULL,
    client_ip  VARCHAR(45) NOT NULL,
    share_name VARCHAR(64) NOT NULL,
    operation  VARCHAR(30) NOT NULL,
    result     VARCHAR(8) NOT NULL,
    detail     VARCHAR(500) NOT NULL DEFAULT '',
    INDEX idx_time (event_time),
    INDEX idx_user (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
