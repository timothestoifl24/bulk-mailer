import { h } from "vue";
import DefaultTheme from "vitepress/theme";
import ChannelSwitch from "./ChannelSwitch.vue";
import DevBanner from "./DevBanner.vue";
import "./style.css";

// The default theme, plus the production/development switch and the banner on
// the development docs (see DOCS_CHANNEL in config.mts).
export default {
  extends: DefaultTheme,
  Layout: () =>
    h(DefaultTheme.Layout, null, {
      "layout-top": () => h(DevBanner),
      "nav-bar-content-after": () => h(ChannelSwitch),
      // Mobile: a "Version" row under Appearance in the menu (the bar copy hides
      // below 768px; style.css moves the row above the social links).
      "nav-screen-content-after": () => h(ChannelSwitch, { variant: "screen" }),
    }),
};
