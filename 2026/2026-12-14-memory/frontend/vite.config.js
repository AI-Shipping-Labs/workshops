export default {
  server: {
    proxy: {
      '/ask': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
      '/instructions': 'http://localhost:8000',
      '/memories': 'http://localhost:8000',
    },
  },
};
