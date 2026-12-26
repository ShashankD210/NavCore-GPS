# NavCore backup failure alert hook

Install an executable at `/usr/local/sbin/navcore-backup-alert` on the deployment host.
The systemd failure unit invokes it with the failed unit name as its only argument.
Configure the executable to notify your chosen monitoring/incident channel and exit
non-zero if notification delivery fails. Do not put credentials in this repository.
