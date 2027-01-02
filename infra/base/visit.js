// Runs in CloudFront for every request. Terraform puts the real address in place of example.com.
function handler(event) {
  var request = event.request;
  // www and the cloudfront.net address go to our own name.
  if (request.headers.host.value !== "example.com") {
    return {
      statusCode: 301,
      statusDescription: "Moved Permanently",
      headers: { location: { value: "https://example.com" + request.uri } },
    };
  }
  // Pages such as /transactions are all drawn by index.html. Files have a dot in their name.
  if (!request.uri.startsWith("/api/") && !request.uri.split("/").pop().includes(".")) {
    request.uri = "/index.html";
  }
  return request;
}
