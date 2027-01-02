#!/bin/bash
# Runs once when a server starts. Terraform fills in the values in $${...}.
set -euo pipefail

retry() {
  for _ in 1 2 3 4 5; do
    "$@" && return
    sleep 10
  done
  return 1
}
secret() {
  aws ssm get-parameter --region us-east-1 --with-decryption --name "$1" \
    --query Parameter.Value --output text
}

retry dnf install --quiet --assumeyes docker openssl
systemctl enable --now docker

# Kept in memory, readable only by root and the app's own user (1000).
umask 077
mkdir -p /run/tls
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN=fraud \
  -keyout /run/tls/key.pem -out /run/tls/cert.pem 2>/dev/null
chown -R 1000 /run/tls

db_password=$(retry secret /fraud/app/db-password)
cache_token=$(retry secret /fraud/app/cache-token)
%{ for key, path in secrets ~}
${key}=$(retry secret ${path})
%{ endfor ~}
cat >/run/app.env <<END
DATABASE_URL=postgresql://fraud_app:$db_password@${db_address}
CACHE_URL=rediss://:$cache_token@${cache_host}:6379/0
%{ for key, value in settings ~}
${key}=${value}
%{ endfor ~}
%{ for key, path in secrets ~}
${key}=$${${key}}
%{ endfor ~}
END

registry=${split("/", image)[0]}
sign_in() {
  aws ecr get-login-password --region us-east-1 |
    docker login --username AWS --password-stdin "$registry"
}
retry sign_in
retry docker pull --quiet ${image}
docker run --detach --name app --restart unless-stopped --network host \
  --env-file /run/app.env --volume /run/tls:/run/tls:ro \
  --log-driver awslogs --log-opt awslogs-region=us-east-1 \
  --log-opt awslogs-group=/fraud/${name} \
  ${image} ${command}
rm /run/app.env
