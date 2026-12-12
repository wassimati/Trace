/** The driver's page reads the token from the fragment, which browsers never send (D-78). */
export const ackUrl = (token: string) => `${window.location.origin}/ack#${token}`
