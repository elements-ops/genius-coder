# 用 nginx 和 certbot 部署

把当前站点部署到库存里的一台 Linux 服务器：写入 nginx 配置，并用 certbot 申请证书。需要服务器上已有 nginx 和 certbot，以及指向这台机器的域名。

参数写在部署脚本顶部：`SERVER_NAME` 和 `WEB_ROOT`。不要把私钥写进这个文件。
