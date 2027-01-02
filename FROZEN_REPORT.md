# Recovered frozen strategies — prospective paper adapters

Observed quote fills only. OFREV uses exact frozen signal and weekly allocation, with explicitly delayed observed-quote execution. BACM uses snapshots captured before the next UTC mark. No broker orders.

Last quote: 2027-01-02T09:02:16+00:00

| Strategy | Equity | Return | Max observed DD | Fills | Fees | Target |
|---|---:|---:|---:|---:|---:|---:|
| OFREV-40bp | $10000.00 | 0.00% | 0.00% | 0 | $0.00 | 0.0% |
| OFREV-20bp | $10000.00 | 0.00% | 0.00% | 0 | $0.00 | 0.0% |
| OFREV-100bp | $10000.00 | 0.00% | 0.00% | 0 | $0.00 | 0.0% |
| BACM-v3-20bp | $10000.00 | 0.00% | 0.00% | 0 | $0.00 | 0.0% |
| BACM-v3-40bp | $10000.00 | 0.00% | 0.00% | 0 | $0.00 | 0.0% |
| BACM-v3-100bp | $10000.00 | 0.00% | 0.00% | 0 | $0.00 | 0.0% |
| BACM-cycle | $9999.29 | -0.01% | 1.06% | 1 | $39.84 | 100.0% |
| BACM-cycle-macro | $10000.00 | 0.00% | 0.00% | 0 | $0.00 | 0.0% |
| BACM-halving | $9880.17 | -1.20% | 10.12% | 1 | $39.84 | 100.0% |
| BACM-buy-hold | $9880.17 | -1.20% | 10.12% | 1 | $39.84 | 100.0% |

## Data and execution status

- **OFREV:** observed weekly decision; cash
- **BACM:** missing prior snapshot; primary cash
- **BACM inputs:** missing: {'macro': 'The read operation timed out'}

Source timestamps and hashes, actual simulated fills and marks: frozen_state.json. Exact UDS-LS25 and OFAC-7 not recovered.
