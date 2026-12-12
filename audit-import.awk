# Turns Samba full_audit lines (from rsyslog) into SQL value tuples for the audit_events table.
# Used by "sambactl audit-sync". Quote and backslash characters are replaced so values are SQL-safe.
BEGIN {
    split("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec", mn, " ")
    for (i = 1; i <= 12; i++) mon[mn[i]] = i
}
function clean(s, max) { gsub(/\047|\134|\t|\r/, "?", s); return substr(s, 1, max) }
{
    line = $0
    p = index(line, "smbd_audit"); if (!p) next
    head = substr(line, 1, p - 1); tail = substr(line, p)
    sub(/^smbd_audit[^:]*: */, "", tail)
    n = split(tail, f, "|"); if (n < 5) next
    if (head ~ /^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T/) {          # 2026-12-11T09:15:01+06:00
        ts = substr(head, 1, 19); sub("T", " ", ts)
    } else {                                                              # Dec 11 09:15:01 (no year)
        split(head, h, " ")
        if (!(h[1] in mon)) next
        m = mon[h[1]]; d = h[2] + 0; y = year
        if (m > cur_m || (m == cur_m && d > cur_d + 1)) y = year - 1
        ts = sprintf("%04d-%02d-%02d %s", y, m, d, h[3])
    }
    detail = f[6]; for (i = 7; i <= n; i++) detail = detail " " f[i]
    res = (substr(f[5], 1, 2) == "ok") ? "ok" : "fail"
    c = ++seen[line]                                                      # identical lines stay distinct
    printf "(SHA1('%s#%d'),'%s','%s','%s','%s','%s','%s','%s')\n", clean(line, 2000), c, ts, clean(f[1], 31), clean(f[2], 45), clean(f[3], 64), clean(f[4], 30), res, clean(detail, 500)
}
