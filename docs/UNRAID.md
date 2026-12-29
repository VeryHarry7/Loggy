# Loggy on Unraid

## Install

1. In the Unraid web page, open the terminal (`>_`) and download the template:

   ```bash
   wget -O /boot/config/plugins/dockerMan/templates-user/my-loggy.xml \
     https://raw.githubusercontent.com/VeryHarry7/Loggy/master/unraid/loggy.xml
   ```

2. Go to **Docker**, then **Add Container**, and pick **loggy** in the **Template** list.
3. Fill in **Password**, check that port 8181 is free, and click **Apply**.
4. Open `http://your-server-ip:8181`. The browser asks for the password. Any user name works.
5. Under **Settings**, paste your Anthropic API key and click **Check and save**.
6. Under **Sources**, switch off anything you don't want sent to Claude.

The first collection reads the last three days, so give it a minute or two before you ask something.

## Upgrade from version 0.9

Do this before the install steps:

1. Stop the old container and copy its data folder somewhere safe. It's the folder that holds `conversations.db`.
2. Remove the old container, but not its data folder.
3. Delete the scheduled job that ran `aggregate-logs.sh` or `aggregate-logs-enhanced.sh`, if you had one. Loggy now collects logs itself.

In install step 3, set **Data** to the old data folder. Loggy keeps your conversations, settings and API key, and saves its own copy of the old database as `conversations.db.pre-v2.bak`. Containers it hasn't seen before start switched off, because you had already chosen your sources.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `denied` or `unauthorized` when pulling the image | The package on GitHub is still private. Its owner can make it public under **Package settings**, **Change visibility**. |
| No containers under **Sources** | Check that **Docker socket** is `/var/run/docker.sock` on both sides. |
| "Loggy is not allowed to read /var/log/syslog" | Set **PUID** to `0` (under **Show more settings**). Loggy then runs as root inside its container. |
| Syslog times are off by hours | Check the time zone under Unraid's **Settings**, **Date and Time**, then restart Loggy. |
| Container won't start | Click its icon and choose **Logs**. |
