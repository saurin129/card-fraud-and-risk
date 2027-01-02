# Put the demo on AWS

You do this once, on your Mac. It takes about an hour, plus the wait for the domain, which can be up to two days. After that you only use the **Wake** and **Sleep** buttons on GitHub.

**Cost:** about $2.50 a month while asleep and $0.16 an hour while awake. Nothing that charges by the hour is created until you run Wake in step 6.

Never commit `terraform.tfvars` or paste its contents, your account ID or any key into an issue or a chat. Git already ignores the file.

## 1. Get ready

```sh
brew install awscli jq hashicorp/tap/terraform
aws login
eval "$(aws configure export-credentials --format env)"
aws sts get-caller-identity
```

`aws login` opens the browser. Sign in with an administrator user, not the root user. The last command shows which account you are in. If a later command says the credentials have expired, run the second and third lines again.

Make the private place where Terraform keeps its notes, then your settings file:

```sh
infra/first-time.sh
cd infra/base
cp terraform.tfvars.example terraform.tfvars
```

Open `terraform.tfvars` and fill in your domain, your email address and the repository. This prints the repository value, after you replace OWNER/REPO:

```sh
curl -s https://api.github.com/repos/OWNER/REPO | jq -r '"\(.owner.login)@\(.owner.id)/\(.name)@\(.id)"'
```

The agents use Claude Sonnet 4.6. To use another model from the README, also add a line such as `agent_model = "us.anthropic.claude-haiku-4-5-20251001-v1:0"`.

## 2. Create the DNS zone

```sh
terraform apply -target=aws_route53_zone.main
```

Read the plan. It should add one thing. Type `yes`. It then shows four nameservers.

## 3. Point the domain at AWS

**This stops the domain's current forwarding.** At the company where you bought the domain:

1. Write down the forwarding address, and look for email (MX) records. If there are any, stop here, because they must be copied first.
2. Turn DNSSEC off if it is on.
3. Replace the nameservers with the four from step 2.

To undo it, switch back to the company's own nameservers and add the forwarding again. Check whether the change has arrived, with your own domain:

```sh
dig +short NS example.com
```

Go on when it shows the four AWS nameservers.

## 4. Create the part that stays

```sh
terraform apply
```

Read the plan. It should add things and destroy nothing. It waits for the certificate and for CloudFront, often 10 to 20 minutes. AWS then emails you to confirm the alerts: open the link in that email.

Your domain now answers, but has no page yet.

## 5. Let GitHub use it

In the repository on GitHub, open **Settings**, then **Secrets and variables**, then **Actions**.

- Under **Secrets**, add `AWS_ACCOUNT_ID` with the 12-digit number from step 1.
- Under **Variables**, add `AWS_READY` with the value `true`. This turns on the hourly check that puts the demo to sleep.

GitHub gets no AWS key. It signs in for a short time, and only from the `main` branch.

## 6. Publish and wake it

On the repository's **Actions** page:

1. Run **Deploy**. It publishes the app and the web pages. Your domain then says "The demo is asleep".
2. Run **Wake** and choose how many hours. It takes about 20 minutes, a guess until the first run.

Each mock person has their own random password. This shows them:

```sh
aws ssm get-parameter --with-decryption --name /fraud/setup/demo-passwords \
  --query Parameter.Value --output text | jq
```

Run **Sleep** when you are done. If you forget, it sleeps by itself within an hour after the time you chose. Its data is kept.

## Later

- **New version:** merge to `main`, then run **Deploy**, asleep or awake.
- **More time:** run **Wake** again while it is awake.
- **Real AI agents:** first get `make agent-check` to pass on your Mac with the same model. Then add the GitHub variable `AGENTS` with the value `bedrock` and run **Wake**.
- **Another model:** change `agent_model` in `terraform.tfvars`, run `terraform apply` in `infra/base`, then run **Wake**.

## If something fails

- **Wake or Sleep says a permission is missing:** these permissions could not be tried without a real account. Send the action it names, such as `ec2:CreateRoute`. Running the button again after the fix is safe.
- **Wake fails halfway:** run **Sleep**, so that nothing keeps charging.
- **Sleep fails:** it deletes nothing unless the database was saved first. Run it again. If it keeps failing, the demo keeps charging about $0.16 an hour. Budget emails come at $10 and $25 in a month.
- **The demo does not answer after Wake:** look in CloudWatch under `/fraud/api`, `/fraud/worker` and `/fraud/setup`.
