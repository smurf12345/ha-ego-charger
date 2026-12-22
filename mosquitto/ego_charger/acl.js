// Topics a charger may use: its own messages and its own registration replies.
// acc: 1 = receive, 2 = publish, 4 = subscribe
function check(username, topic, clientid, acc) {
  if (!/^(0ne|global\.azure)/i.test(username)) return true; // normal logins: as before
  if (!/^584348[0-9A-F]{14}$/.test(clientid)) return false;
  var own = "devices/" + clientid + "/messages/";
  var end = "&id=" + clientid;
  if (acc === 2) return topic.indexOf(own + "events/") === 0 ||
                        topic.indexOf("$dps/registrations/PUT/") === 0 ||
                        topic.indexOf("$dps/registrations/GET/") === 0;
  if (acc === 4) return topic === "$dps/registrations/res/#" || topic === own + "devicebound/#";
  if (acc === 1) return topic.indexOf(own + "devicebound/") === 0 ||
                        (topic.indexOf("$dps/registrations/res/") === 0 &&
                         topic.slice(-end.length) === end);
  return false;
}
check(username, topic, clientid, acc);
