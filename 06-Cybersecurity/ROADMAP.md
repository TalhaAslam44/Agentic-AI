# Security Analyst Roadmap

**Goal:** get a first job as a security analyst (also called a SOC analyst), learning ethical hacking alongside it.

**Why this job first:** the junior posts we found asked for less experience than the penetration testing ones, and searching logs for attacks makes use of Python and data skills. Penetration testing and AI security can come after.

## How we work
1. You get one small exercise at a time, with every part explained.
2. You do it yourself. Nobody runs it for you.
3. You send back what you saw and what you think it means.
4. We fix misunderstandings, then move on.

## Rules
- Only test what you own, or what you have written permission to test.
- University computers, other people's Wi-Fi and real websites are off limits.
- Practice targets run on this PC only and are never opened to the network.
- Results about your own PC or network go in the `private/` folder, which Git ignores. This repository is public.

## Your lab
| Part | What we use | Notes |
|---|---|---|
| Linux | The Ubuntu 24.04 you already have | Nmap, Docker and the other tools are installed during the exercises |
| Log monitoring (SIEM) | [Splunk Free](https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configure-splunk-licenses/about-splunk-free) | 500 MB of logs a day, and it does not expire |
| Attack logs to study | [Boss of the SOC v1](https://github.com/splunk/botsv1), attack-only version | 135 MB download |
| Practice websites | Your Flask app, [PortSwigger labs](https://portswigger.net/web-security), [Juice Shop](https://github.com/juice-shop/juice-shop), [DVWA](https://github.com/digininja/DVWA) | All free |

Two things to know about Splunk Free:
- It has no login screen, so anyone who can reach it is an administrator. Keep it on this PC only.
- It has no alerts. The 60-day trial does, so do the alert exercises first.

Wazuh, another free SIEM, [recommends 8 GB of memory and 120 GB of disk](https://documentation.wazuh.com/current/quickstart.html), which is more disk than this PC has free.

---

## Stage 1: Networks and Linux
- [x] 1.1 List the open ports on your PC and find one that could be a risk
- [x] 1.2 Work out who can really reach that port, then restrict it
- [x ] 1.3 Learn IP addresses and DNS by following one website visit in Wireshark
- [ ] 1.4 Learn the Linux command line: files, users and permissions
- [ ] 1.5 Install Nmap and scan your own PC
- [ ] 1.6 Write a port scanner in Python and compare it with Nmap

**Show employers:** your port scanner, with a clear README.

**Move on when** you can explain, without notes, what happens between typing a web address and seeing the page.

## Stage 2: Logs and attack detection
- [ ] 2.1 Read the login log in Ubuntu and explain each part of a line
- [ ] 2.2 Set up SSH in Ubuntu, fail to log in on purpose, and find the evidence
- [ ] 2.3 Find successful and failed logins in the Windows event log
- [ ] 2.4 Write a Python tool that spots password guessing in a log
- [ ] 2.5 Install Splunk, load your logs, and create an alert during the trial
- [ ] 2.6 Investigate the Boss of the SOC attack and write an incident report
- [ ] 2.7 Match what you found to MITRE ATT&CK, the standard list of attacker techniques
- [ ] 2.8 Examine a phishing email safely

**Show employers:** your detection tool and your incident report.

**Move on when** you can take a strange log entry and say what happened, how serious it is, and what to check next.

## Stage 3: Website hacking
- [ ] 3.1 Learn how requests, cookies and sessions work, using your browser and Burp Suite Community
- [ ] 3.2 Find out why `debug=True` in your Flask app is dangerous on a public website
- [ ] 3.3 Add a login, a search and a comment page to a copy of your Flask app, with weaknesses left in
- [ ] 3.4 Attack your copy: SQL injection, cross-site scripting and broken access control
- [ ] 3.5 Fix each weakness and prove that the attack no longer works
- [ ] 3.6 Do the PortSwigger beginner labs on the same topics
- [ ] 3.7 Install Docker and solve the easier Juice Shop challenges

**Show employers:** a report on your Flask app, with each weakness, its proof and its fix.

**Move on when** you can find and fix those three weaknesses in code you haven't seen before.

## Stage 4: Attack and defend
- [ ] 4.1 Run DVWA, a deliberately weak website, on this PC only
- [ ] 4.2 Do a full test: plan, scan, find a weakness, use it, write it down
- [ ] 4.3 Load the website's logs into Splunk and find your own attack
- [ ] 4.4 Write a search that would catch the same attack next time
- [ ] 4.5 Write two reports: one as the attacker, one as the defender

**Show employers:** the pair of reports. They show that you understand both sides.

**Move on when** you can match every step of your attack to a log entry, or explain why it left none.

## Stage 5: AI security
- [ ] 5.1 Learn the OWASP Top 10 for AI language model apps
- [ ] 5.2 List what could go wrong in your Citizen Helper, such as false emergency advice
- [ ] 5.3 Try to trick your local copy with prompt injection (hidden or misleading instructions)
- [ ] 5.4 Add protections, then run the same attacks again
- [ ] 5.5 Write up what worked, what failed and what is still weak

**Show employers:** your AI security report. Few beginners will have one.

**Move on when** you can explain why prompt injection can be reduced but not fully removed.

## Stage 6: Getting the job
- [ ] 6.1 Write a one-page security analyst resume built on these projects
- [ ] 6.2 Tidy the GitHub projects and check that they contain nothing private
- [ ] 6.3 Practise interview questions and live log investigations
- [ ] 6.4 Collect current job posts, list the skills they repeat, and fill the gaps
- [ ] 6.5 Apply

You don't need to finish everything before applying. Start once stages 1 to 3 are done.

---

## Certificates
Don't buy one yet. Decide after stage 3.

- **CompTIA Security+** was named in both Lahore analyst posts we read. It costs about [$439 in the US](https://hackerdna.com/blog/cout-certification-security-plus), and we haven't found a price for Pakistan. Study for the newer version, [SY0-801](https://www.comptia.org/en/certifications/security/v8/).
- **ISC2 Certified in Cybersecurity** is no longer free. [The free offer closed to new people](https://www.isc2.org/1MCC) in May 2026.

## What this is based on
Checked on 1 January 2027. We could read only three Pakistani job posts in full, two of them already closed:
- [Analyst, Lahore](https://www.talentmate.com/jobs/india/lahore-pakistan/soc-analyst-l1/2611-59986-74): 0 to 1 years of experience
- [Analyst, Lahore](https://gcs-information-technology-solutions.careers-page.com/jobs/e6d10a29-8537-4f10-b81c-125d112d95fb): 2 to 3 years, with night and weekend shifts
- [Junior penetration tester, Islamabad](https://www.getpakjob.com/jobs/view/junior-penetration-tester): 2 years, posted in 2024

That is a small sample, so step 6.4 checks the market again before you apply.
