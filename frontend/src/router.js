import { createRouter, createWebHistory } from "vue-router";
import { loadSession, session } from "./api";
import Home from "./views/Home.vue";
import { navigationScroll } from "./navigation-scroll";

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: navigationScroll,
  routes: [
    { path: "/", component: Home },
    { path: "/read", component: () => import("./views/Reader.vue") },
    {
      path: "/me/membership",
      meta: { auth: true },
      component: () => import("./views/Membership.vue"),
    },
    {
      path: "/ranking",
      meta: { auth: true, member: true },
      component: () => import("./views/Ranking.vue"),
    },
    {
      path: "/manage/memberships",
      meta: { auth: true, staff: true },
      component: () => import("./views/MembershipAdmin.vue"),
    },
    {
      path: "/archive",
      meta: { auth: true, member: true },
      component: () => import("./views/Archive.vue"),
    },
    { path: "/issues/:id", component: () => import("./views/Issue.vue") },
    ...[
      "login",
      "register",
      "forgot-password",
      "verify-email",
      "reset-password",
      "unsubscribe",
    ].map((name) => ({
      path: "/" + name,
      component: () => import("./views/Auth.vue"),
    })),
    {
      path: "/me",
      redirect: "/me/subscriptions",
    },
    {
      path: "/me/subscriptions",
      component: () => import("./views/Profile.vue"),
      meta: { auth: true },
    },
    {
      path: "/me/favorites",
      component: () => import("./views/Favorites.vue"),
      meta: { auth: true, member: true },
    },
    {
      path: "/manage/featured",
      component: () => import("./views/FeaturedAdmin.vue"),
      meta: { auth: true, staff: true },
    },
    {
      path: "/manage",
      component: () => import("./views/Manage.vue"),
      meta: { auth: true, staff: true },
    },
    {
      path: "/:pathMatch(.*)*",
      component: () => import("./views/NotFound.vue"),
    },
  ],
});
router.beforeEach(async (to) => {
  if (!session.ready || to.meta.member || to.meta.staff) {
    try {
      await loadSession();
    } catch {
      /* Public pages display their own connection errors. */
    }
  }
  if (to.meta.auth && !session.user)
    return { path: "/login", query: { next: to.fullPath } };
  if (to.meta.member && !session.user?.is_member) return "/me/membership";
  if (to.meta.staff && !session.user?.is_staff) return "/me";
});
export default router;
