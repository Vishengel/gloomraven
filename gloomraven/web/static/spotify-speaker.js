// The Pi itself as Spotify speaker "Woonkamer", with Spotify's player for web pages, which needs the browser's DRM
// (Widevine, in the Pi's Chromium). For any app on the account: Gloomraven plays each phase's playlist on it once it's
// picked in the Spotify app. The TV page loads it, and the kiosk keeps that page open also while the TV switch is
// Off, so the speaker is always there. Only the Pi itself gets a token
async function fetchPlayerToken() {
  try {
    const response = await fetch("/api/music/player-token");
    if (response.ok) {
      return (await response.json()).access_token;
    }
    console.warn("No Spotify speaker yet:", (await response.json()).detail);
  } catch (error) {
    console.warn("No Spotify speaker yet, Gloomraven is not reachable:", error);
  }
  return null;
}

window.onSpotifyWebPlaybackSDKReady = async () => {
  // Wait for Gloomraven's Spotify login, e.g. while it starts after the Pi booted
  while (!(await fetchPlayerToken())) {
    await new Promise((resolve) => setTimeout(resolve, 60_000));
  }
  const player = new Spotify.Player({
    name: "Woonkamer",
    volume: 1,  // The music's volume is the one in the Spotify app
    getOAuthToken: async (giveToken) => giveToken(await fetchPlayerToken()),
  });
  for (const event of ["initialization_error", "authentication_error", "account_error", "playback_error"]) {
    player.addListener(event, ({ message }) => console.warn(`Spotify speaker, ${event}: ${message}`));
  }
  player.addListener("ready", () => console.info("Spotify speaker Woonkamer is ready"));
  player.connect();
};
