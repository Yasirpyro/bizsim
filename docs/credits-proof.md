# Google Cloud usage and buildathon credits

## Credit claim

Google Builders Hub confirmed the Devfest buildathon credit claim. The Cloud Billing Projects view also shows the `bizsim-907b8` project linked to the Devfest event credit account.

![Google Builders Hub confirms the Devfest buildathon credit claim](evidence/devfest-credit-claim.png)

## Cloud services used

| Service | Role in BizSim |
| --- | --- |
| Cloud Run | Hosts the simulation API and generates the viability reports. |
| Firestore | Stores blueprints, simulation runs, event history, and shared reports. |
| Vertex AI | Runs Gemini calls for market events and Coach reviews. |

### Cloud Run deployment

The Cloud Run overview shows the BizSim backend service with a green status indicator.

![Google Cloud Run overview showing the deployed BizSim backend service](evidence/bizsim-cloud-run.png)

The hosted acceptance checks record successful agent calls and report downloads. [Release verification notes](progress.md)

For a record of how much credit was applied, use the Cloud Billing report for the event account. Filter to the BizSim project and the buildathon dates, group by service, and include promotional credits when the report shows them. [Google Cloud Billing Reports](https://docs.cloud.google.com/billing/docs/how-to/reports)
