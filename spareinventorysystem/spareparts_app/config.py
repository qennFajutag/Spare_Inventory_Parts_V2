import os

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev_secret_key_change_me")
    MYSQL_HOST = os.environ.get("MYSQL_HOST", "127.0.0.1")
    MYSQL_USER = os.environ.get("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "")
    MYSQL_DB = os.environ.get("MYSQL_DB", "spareparts_db")
    MYSQL_CURSORCLASS = "DictCursor"
    MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))

class DevConfig(Config):
    DEBUG = True

config = {
    'default': DevConfig,
}
