export default {
  server: {
    proxy: {
      '/ask': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
      '/refunds': 'http://localhost:8000',
      '/me': 'http://localhost:8000',
    },
  },
};
