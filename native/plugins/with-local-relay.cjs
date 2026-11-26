const { withAndroidManifest } = require('expo/config-plugins');
module.exports = function withLocalRelay(config) {
  return withAndroidManifest(config, config => {
    const app = config.modResults.manifest.application[0];
    app.$['android:usesCleartextTraffic'] = 'true';
    app.$['android:allowBackup'] = 'false';
    return config;
  });
};
