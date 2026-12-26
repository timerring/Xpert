# Chrome Web Store releases

When `CWS_AUTO_SUBMIT` is `true`, the Release workflow calls [Chrome Web Store](../.github/workflows/chrome-web-store.yml) after a tested GitHub Release goes public. The call passes the tested commit and tag directly. This also works when GitHub's built-in token publishes the release and [suppresses follow-up events](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow).

## Check or retry a release

1. Open **Actions → Chrome Web Store → Run workflow** on `main`. Enter the latest stable release tag, for example `v0.4.1`.
2. Run **check** first. This uses a read-only Google token and makes a live status query. The summary includes the verified SHA-256 and the store version.
3. Select **submit** to retry. The workflow rechecks the public release and active review. An identical pending or published version skips store writes. An older target, another active review, a staged item, a policy warning or broader access requires attention.

The workflow compares the ZIP against `SHA256SUMS` and the files at the Git tag on the history of `main`. It checks permissions and content script scope against both the reviewed allowlist and the currently published version. New access needs an explicit review of the packaging rules. The workflow targets only Xpert and keeps the current distribution settings. It requests normal review, blocks on validation warnings and selects automatic publication after approval.

Google's [status API](https://developer.chrome.com/docs/webstore/api/reference/rest/v2/publishers.items/fetchStatus) reports published and submitted revisions. It omits the identity of an unsubmitted draft. Keep dashboard uploads separate from CI. After an interrupted upload or an uncertain submission, inspect **Package** and **Status** before retrying. If the exact ZIP is already a draft and Google refuses another upload, verify it and finish that submission in the dashboard. The workflow only publishes after a confirmed upload in the same run. An earlier review stays in place until Google or the publisher resolves it. Retry the latest release after that review ends.

The release commit has a **Chrome Web Store / review** status. A scheduled run checks it every six hours. Approval updates the status to success. Rejection or cancellation sets failure and fails the monitoring run on that transition. Configure GitHub Actions notifications for workflow alerts. If publication is unconfirmed, inspect the dashboard and use **submit** to reconcile the status. Disable automatic submission and monitoring by setting `CWS_AUTO_SUBMIT` to `false`. Manual checks and retries remain available.

## One-time identity setup

Use the existing [publisher service account](https://developer.chrome.com/docs/webstore/service-accounts). It can manage **every extension of the publisher**. Keep its existing bindings intact. Protect changes to the two workflows, the scripts they run and the main branch. Configure a dedicated [Workload Identity Federation](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines) pool and GitHub OIDC provider in its project. Enable the Chrome Web Store and IAM Service Account Credentials APIs. The job exchanges its OIDC identity for a short-lived token. No key file, browser session or personal refresh token is required.

Use issuer `https://token.actions.githubusercontent.com`, map `google.subject=assertion.sub` and `attribute.repository_id=assertion.repository_id`, and restrict the provider with this CEL condition. It covers both [reusable workflow claims](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows) and direct runs.

```text
assertion.repository_owner_id == '89397553' &&
assertion.repository_id == '1310885097' &&
assertion.ref == 'refs/heads/main' && (
  (assertion.event_name in ['workflow_dispatch', 'schedule'] &&
   assertion.workflow_ref == 'timerring/Xpert/.github/workflows/chrome-web-store.yml@refs/heads/main') ||
  (assertion.event_name in ['push', 'workflow_dispatch'] &&
   assertion.workflow_ref == 'timerring/Xpert/.github/workflows/release.yml@refs/heads/main' &&
   assertion.job_workflow_ref == 'timerring/Xpert/.github/workflows/chrome-web-store.yml@refs/heads/main')
)
```

Grant the following principal `roles/iam.workloadIdentityUser` on that service account only. Substitute the numeric project number and dedicated pool ID.

```text
principalSet://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/POOL_ID/attribute.repository_id/1310885097
```

Configure these **Actions repository variables**. The publisher ID is available in the Developer Dashboard URL.

| Variable | Value |
| --- | --- |
| `CWS_PUBLISHER_ID` | Xpert's publisher UUID |
| `CWS_SERVICE_ACCOUNT` | Bound service account email |
| `CWS_WORKLOAD_IDENTITY_PROVIDER` | `projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/POOL_ID/providers/PROVIDER_ID` |
| `CWS_AUTO_SUBMIT` | Set to `true` after the first successful **check** on `main` |

For offline regression tests run `python3 -m unittest discover -s tests -p 'test_*.py'`. PR CI runs these tests with mocked services. Store authorization is reserved for the main-branch store job.
