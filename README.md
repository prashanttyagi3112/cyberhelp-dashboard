# Cyberhelp Dashboard

Password-protected submissions and margin dashboard for Cyberhelp LLC, modeled on the Soloh Margin Dashboard.

**Live:** https://prashanttyagi3112.github.io/cyberhelp-dashboard/

## Tabs
Overview (submission pipeline + placement margins) · **Submissions** (submission log, pipeline stages, max W2 at 10% margin) · Onboarding · Active Clinicians · Completed · Cancelled offers · Client Health, Methods and Fees · Data quality

## Method (same rules as the Cyberhelp pay package calculator)
| Item | Rule |
|---|---|
| Payroll load | **9.5%** on W2 pay only (regular, OT, NBO), not stipend |
| Onboarding cost | **$300** per initial contract (not extensions) |
| MSP / NBO | Per client; state clients default to 0% MSP and 0 NBO |
| Target | **10%** net margin = net profit ÷ net revenue |
| Weeks | round((end − start) ÷ 7) |

## Data and protection
- All data is encrypted (AES-256-GCM, PBKDF2-SHA256, 310,000 rounds) inside `index.html` and `data/records.enc`.
- `data/cyberhelp.json` (plain data) is never committed.

## Updating
```bash
python3 build.py --password "$DASHBOARD_PASSWORD" --export data/cyberhelp.json   # restore editable data
# edit data/cyberhelp.json (placements, submissions, fees)
python3 build.py --password "$DASHBOARD_PASSWORD"
git add index.html data/records.enc && git commit -m "Update data" && git push
```
