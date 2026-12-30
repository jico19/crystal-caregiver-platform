export const STATE_PACKET_CODE = {
  1: 'FL',
  2: 'IN',
  3: 'GA',
  FL: 'FL',
  IN: 'IN',
  GA: 'GA',
  fl: 'FL',
  in: 'IN',
  ga: 'GA',
  florida: 'FL',
  indiana: 'IN',
  georgia: 'GA',
};

function resolveStateCode(code) {
  if (code in STATE_PACKET_CODE) return STATE_PACKET_CODE[code];
  const normalized = String(code ?? '').trim().toLowerCase();
  return STATE_PACKET_CODE[normalized] || 'FL';
}

export function packetUrl(code) {
  const safe = resolveStateCode(code);
  return `/packets/${safe}-Employment-Packet.pdf`;
}

export const ADMISSION_PACKET_ITEMS = {
  FL: ['Client Admission Record', 'Authorization for Service', 'Plan of Care Overview', 'Home Care Agreement', 'Client Rights Notice'],
  IN: ['Client Admission Record', 'Authorization for Service', 'Plan of Care Overview', 'Home Care Agreement', 'Client Rights Notice'],
  GA: ['Client Admission Record', 'Authorization for Service', 'Plan of Care Overview', 'Home Care Agreement', 'Client Rights Notice'],
};

export function admissionPacketUrl(code) {
  const safe = resolveStateCode(code);
  return `/packets/${safe}-Admission-Packet.pdf`;
}