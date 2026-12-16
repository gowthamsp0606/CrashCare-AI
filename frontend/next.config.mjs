const isGithubPages = process.env.GITHUB_PAGES === 'true';

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  ...(isGithubPages
    ? {
        output: 'export',
        basePath: '/CrashCare-AI',
        assetPrefix: '/CrashCare-AI/',
        images: { unoptimized: true },
      }
    : {}),
};

export default nextConfig;
