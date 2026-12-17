package org.kidfw.lab;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * Fixed loopback transport for the synthetic Family Console lab.
 * Only HTTP POST to http://127.0.0.1:18744 is permitted. No redirects,
 * no proxy, no retries, no logging of bodies or credentials, bounded payloads.
 */
final class FamilyTransport {
    private static final String BASE_URL = "http://127.0.0.1:18744";
    private static final String[] ALLOWED_PATHS = {
            "/v1/pair", "/v1/sync", "/v1/ack", "/v1/unpair", "/v1/request",
            "/v1/status"
    };
    private static final int CONNECT_TIMEOUT_MS = 8000;
    private static final int READ_TIMEOUT_MS = 8000;
    private static final int MAX_REQUEST_BYTES = 8 * 1024;
    private static final int MAX_RESPONSE_BYTES = 64 * 1024;

    static final class Response {
        final int status;
        final String body;

        Response(int status, String body) {
            this.status = status;
            this.body = body;
        }
    }

    Response post(String path, String jsonBody, String token) throws IOException {
        if (!isAllowedPath(path)) {
            throw new IOException("Unsupported lab endpoint");
        }
        if (jsonBody == null) {
            throw new IOException("Missing request body");
        }
        byte[] bodyBytes = jsonBody.getBytes(StandardCharsets.UTF_8);
        if (bodyBytes.length > MAX_REQUEST_BYTES) {
            throw new IOException("Request payload too large");
        }
        if (token != null && (token.indexOf('\r') >= 0 || token.indexOf('\n') >= 0)) {
            throw new IOException("Invalid credential");
        }
        URL url = new URL(BASE_URL + path);
        if (!"127.0.0.1".equals(url.getHost()) || url.getPort() != 18744) {
            throw new IOException("Unexpected lab endpoint");
        }
        HttpURLConnection connection = (HttpURLConnection) url.openConnection(Proxy.NO_PROXY);
        try {
            connection.setRequestMethod("POST");
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setConnectTimeout(CONNECT_TIMEOUT_MS);
            connection.setReadTimeout(READ_TIMEOUT_MS);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Accept", "application/json");
            if (token != null) {
                connection.setRequestProperty("Authorization", "Bearer " + token);
            }
            connection.setDoOutput(true);
            connection.setFixedLengthStreamingMode(bodyBytes.length);
            try (OutputStream output = connection.getOutputStream()) {
                output.write(bodyBytes);
                output.flush();
            }
            int status = connection.getResponseCode();
            if (status >= 300 && status < 400) {
                // Redirects are rejected outright; never follow or inspect Location.
                throw new IOException("Redirects are not allowed");
            }
            InputStream input = status >= 400 ? connection.getErrorStream()
                    : connection.getInputStream();
            final String body;
            if (input == null) {
                body = "";
            } else {
                try (InputStream stream = input) {
                    body = readBounded(stream);
                }
            }
            return new Response(status, body);
        } finally {
            connection.disconnect();
        }
    }

    private static boolean isAllowedPath(String path) {
        if (path == null) {
            return false;
        }
        for (String allowed : ALLOWED_PATHS) {
            if (allowed.equals(path)) {
                return true;
            }
        }
        return false;
    }

    private static String readBounded(InputStream input) throws IOException {
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] chunk = new byte[4096];
        int total = 0;
        int read;
        while ((read = input.read(chunk)) != -1) {
            total += read;
            if (total > MAX_RESPONSE_BYTES) {
                throw new IOException("Response payload too large");
            }
            buffer.write(chunk, 0, read);
        }
        return new String(buffer.toByteArray(), StandardCharsets.UTF_8);
    }
}
