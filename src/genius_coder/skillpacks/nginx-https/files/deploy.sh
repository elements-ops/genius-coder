#!/bin/sh
# 在目标服务器上执行。把域名和目录改成你的。
set -eu
SERVER_NAME="${SERVER_NAME:-example.com}"
WEB_ROOT="${WEB_ROOT:-/var/www/example}"
mkdir -p "$WEB_ROOT"
cp nginx-site.conf "/etc/nginx/sites-available/$SERVER_NAME"
ln -sfn "/etc/nginx/sites-available/$SERVER_NAME" "/etc/nginx/sites-enabled/$SERVER_NAME"
nginx -t
systemctl reload nginx
certbot --nginx -d "$SERVER_NAME" --non-interactive --agree-tos -m "admin@$SERVER_NAME" || echo "certbot 没有完成。请检查域名是否指向这台机器。"
