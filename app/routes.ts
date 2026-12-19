import { type RouteConfig, index, route } from "@react-router/dev/routes";

export default [
    index("routes/home.tsx"),
    route('/auth', 'routes/auth.tsx'),
    route('/upload', 'routes/upload.tsx'),
    route('/demo', 'routes/demo.tsx'),
    route('/resume/:id', 'routes/resume.tsx'),
    route('/compare', 'routes/compare.tsx'),
    route('/wipe', 'routes/wipe.tsx')

] satisfies RouteConfig;
