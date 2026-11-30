/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone', // minimal self-contained server for the Docker image
  images: {
    domains: ['i.ytimg.com', 'img.youtube.com', 'yt3.ggpht.com'],
  },
}

module.exports = nextConfig
