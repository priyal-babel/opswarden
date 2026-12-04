# RB-020: TLS certificate expiry
Services: edge
Tags: tls, certificate, x509, expiry, handshake

## 1. Symptoms
Clients report "x509: certificate has expired" or TLS handshake failures at the edge proxy.

## 2. Remediation
Renew the certificate through the certificate manager and reload the edge proxy. This runbook does not apply to internal service errors.
