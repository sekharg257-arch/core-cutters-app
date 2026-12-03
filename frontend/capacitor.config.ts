import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "com.corecutters.monitor",
  appName: "CORE CUTTERS",
  webDir: "dist",
  server: {
    // Point this to your deployed Cloud HTTPS URL (or LAN IP during testing)
    // url: "https://your-core-cutters-cloud-url.onrender.com",
    cleartext: true,
  },
};

export default config;
