# NovaFlow On Qoder Sites

Checked against the first-party Qoder documentation on 2026-11-30:

- https://docs.qoder.com/zh/qoder/sites.md
- https://docs.qoder.com/zh/cli/sites.md

## Platform Facts

Qoder Sites supports:

- Static websites.
- Agent Apps with a Qoder database, Server Functions, and object storage.
- Natural-language build/publish through the `@sites` workflow.
- `/sites` management for deployment, access policy, secrets, logs, analytics,
  pause, restore, and deletion.

Qoder Sites does not document direct execution of an arbitrary Docker image,
long-running Uvicorn process, or local SQLite file. The Free personal plan is
limited to static deployment.

## What This Means For NovaFlow

The current repository is FastAPI + Uvicorn + multiple SQLite databases. It
cannot be uploaded unchanged as a static Qoder Site.

### Recommended Competition Deployment

1. Deploy the product homepage in `static/portal/` to Qoder Sites.
2. Keep the full FastAPI application on the supplied public server.
3. Point “立即体验 Web” to that public application URL.
4. Publish the Qoder Site with “Anyone can access”.

This satisfies the public Qoder Sites showcase and lets judges use the real
application without rewriting its backend.

### Fully Native Qoder Agent App

A native Agent App requires porting:

- FastAPI endpoints to Qoder Server Functions.
- SQLite schemas and queries to the Qoder database.
- File stores to Qoder object storage.
- Authentication/session handling to the Qoder Agent App model.
- The static frontend API base to the Agent App function endpoints.

This is a backend migration, not a normal hosting upload.

## UI Deployment Steps

1. Open Qoder and sign in.
2. In the left sidebar select **Sites** / **站点**.
3. Select **Add Site** / **添加站点**.
4. In the new task keep the `@sites` reference.
5. Attach `D:\Qoder\studyforge\static\portal` and its assets, or attach a
   prepared static distribution.
6. Use this instruction:

```text
将附件中的 NovaFlow 官网构建为响应式静态站点。
保留深蓝到黑的视觉、8 个功能入口、登录/注册、更新日志和支持项目页面。
“立即体验 Web”链接到正式 FastAPI 服务公网地址。
不要上传 studyforge_data、密钥、数据库或用户文件。
先生成预览，不要直接发布；预览确认后再发布。
```

7. Review desktop and mobile previews.
8. Select **Publish** and wait until the state is **Published**.
9. Open **Share → Change access scope → Anyone can access**, then confirm.
10. Copy the public URL and test it in an incognito browser.

## Secrets

Use `/sites` → Environment Variables/Secrets for provider keys. Never commit:

- `studyforge_data/`
- `cloud_auth.db`
- `master.json`
- API keys
- invite-code plaintext files

Values can be written/replaced/deleted through the Qoder panel but cannot be
read back from the panel.

## Verification Checklist

- Public URL opens without a Qoder login when “Anyone can access” is selected.
- `/register`, `/login`, `/docs`, `/changelog`, and `/support` links resolve.
- The “体验 Web” target is HTTPS and reachable from another network.
- No user data or secrets are included in the uploaded static package.
- Desktop and mobile navigation/layout pass.
