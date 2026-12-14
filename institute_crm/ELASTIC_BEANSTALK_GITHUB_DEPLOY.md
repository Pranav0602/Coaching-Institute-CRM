# Deploy backend to Elastic Beanstalk from GitHub (no manual zip)

Pushing to `main` now deploys the backend automatically:

```
git add . && git commit -m "..." && git push origin main
   -> GitHub Actions (.github/workflows/deploy-elasticbeanstalk.yml)
   -> packages institute_crm/ only (manage.py at zip root)
   -> uploads bundle to Elastic Beanstalk's S3 bucket
   -> creates application version github-<sha> and updates the environment
   -> on the instance: collectstatic + migrate (.platform/hooks/predeploy),
      then gunicorn via Procfile
```

Frontend (`institute_crm/frontend/`) and mobile (`institute_crm/mobile/`)
are **not** in the bundle — they deploy separately (Amplify/Vercel), same
as before. `.env`, `media/`, `staticfiles/`, `__pycache__/`, and
`STUDENT_DATA_CRM.xlsx` are also excluded from the bundle.

## One-time setup (≈10 minutes)

### 1. Create a deploy-only IAM user in AWS

IAM → Users → Create user `institute-crm-github-deploy` → attach this
inline policy (replace `<region>` and `<account-id>`), then create an
access key for it (Console → user's Security credentials → Create access key
→ "Application running outside AWS"):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ElasticBeanstalkDeploy",
      "Effect": "Allow",
      "Action": [
        "elasticbeanstalk:CreateApplicationVersion",
        "elasticbeanstalk:UpdateEnvironment",
        "elasticbeanstalk:DescribeEnvironments",
        "elasticbeanstalk:DescribeApplicationVersions"
      ],
      "Resource": "*"
    },
    {
      "Sid": "UploadApplicationBundle",
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::elasticbeanstalk-<region>-<account-id>/*"
    },
    {
      "Sid": "FindApplicationBucket",
      "Effect": "Allow",
      "Action": ["s3:ListBucket", "sts:GetCallerIdentity"],
      "Resource": "*"
    }
  ]
}
```

> The bucket name above is the default bucket Elastic Beanstalk creates
> for application versions. If your environment uses a custom bucket
> (Elastic Beanstalk → your app → Settings), set the `EB_S3_BUCKET`
> variable below to that bucket instead.

### 2. Add GitHub Secrets and Variables

Repo → Settings → Secrets and variables → Actions:

| Kind     | Name                    | Value                                                        |
| -------- | ----------------------- | ------------------------------------------------------------ |
| Secret   | `AWS_ACCESS_KEY_ID`     | access key from step 1                                       |
| Secret   | `AWS_SECRET_ACCESS_KEY` | secret key from step 1                                       |
| Variable | `AWS_REGION`            | e.g. `ap-south-1` (your environment's region)                |
| Variable | `EB_APPLICATION_NAME`   | Elastic Beanstalk application name                           |
| Variable | `EB_ENVIRONMENT_NAME`   | Elastic Beanstalk environment name                           |
| Variable | `EB_S3_BUCKET`          | optional; only if not the default bucket in step 1           |

Never commit AWS keys to the repo, and never paste them into chat/logs.

### 3. Set backend environment properties on Elastic Beanstalk

Elastic Beanstalk → your environment → Configuration → Software →
Environment properties. These are **not** in the zip (`.env` is excluded),
so the app needs them here. Minimum for production (`DEBUG=False` refuses
to start without a real secret key and explicit hosts — see
`institute_crm/settings.py`):

```
DEBUG=True or False          # False in production
DJANGO_SECRET_KEY=<generate: python -c "import secrets;print(secrets.token_urlsafe(64))">
ALLOWED_HOSTS=<your-env>.elasticbeanstalk.com,yourdomain.com
CSRF_TRUSTED_ORIGINS=https://<your-env>.elasticbeanstalk.com,https://yourdomain.com
DATABASE_URL=postgres://user:password@db-host:5432/dbname
# ... plus any other vars from institute_crm/.env.example you use in prod
# (GMAIL_*, FRONTEND_URL, EMAIL_PROVIDER, ...)
```

Use `DATABASE_URL` **or** the split `DB_HOST/DB_NAME/DB_USER/DB_PASSWORD`
vars — `settings.py` prefers `DATABASE_URL` when set.

### 4. Confirm the platform and first deploy

- Your environment must be the **Python** platform (e.g. "Python 3.12 or
  3.13 running on 64bit Amazon Linux 2023"). A Docker-platform environment
  needs a `Dockerfile` at the bundle root instead — say so and the bundle
  can be switched.
- Push any change under `institute_crm/` (or run the workflow manually:
  Actions → "Deploy backend to Elastic Beanstalk" → Run workflow) and
  watch the run. The last step prints the environment status/health.
- On the instance, logs are under `/var/log/eb-engine.log` and
  `/var/log/web.stdout.log` (Elastic Beanstalk → Monitoring → Logs →
  Request logs / instance logs).

## Day to day

- **Deploy:** `git push origin main` (backend changes only).
- **Manual run:** Actions tab → workflow → Run workflow.
- **Rollback:** Elastic Beanstalk → your environment → Application
  versions → pick the previous `github-<sha>` version → Deploy. No re-zip.
- **Failed deploy:** the previous version keeps serving. Read the failed
  run's "Report environment status" step and the instance logs above;
  the usual causes are missing environment properties (step 3) or a
  migration error thrown by the predeploy hook.

## Notes

- Migrations + `collectstatic` run in
  `.platform/hooks/predeploy/01_migrate.sh` before new code serves
  traffic (same steps as `build.sh` used on Render).
- Gunicorn is started from `institute_crm/Procfile`:
  `gunicorn institute_crm.wsgi:application` (gthread, 2 workers × 4
  threads — same sizing as `Dockerfile.backend`).
- Static files are served by WhiteNoise from `STATIC_ROOT`, populated by
  the predeploy hook.
