// Login: accepts EGO chargers by the shape of their name. Their password is an Azure
// signature that nobody can check any more. Everyone else is left to the normal logins.
function check(username, clientid) {
  if (!/^584348[0-9A-F]{14}$/.test(clientid)) return false; // "XCH" + 7 bytes
  var parts = username.split("/");
  return (/^0ne[0-9A-Fa-f]{8}$/.test(parts[0]) && parts[1] === "registrations" && parts[2] === clientid) ||
         (parts[0] === "global.azure-devices-provisioning.net" && parts[1] === clientid);
}
check(username, clientid);
