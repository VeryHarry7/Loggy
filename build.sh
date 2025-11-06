#!/bin/bash
# ============================================
# Loggy Docker Build Script
# Builds and tags Docker images with versioning
# ============================================

set -e

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Function to print colored output
print_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Configuration
DEFAULT_IMAGE_NAME="loggy/loggy"
DEFAULT_VERSION="1.0.0"

# Parse command line arguments
IMAGE_NAME="${1:-$DEFAULT_IMAGE_NAME}"
VERSION="${2:-$DEFAULT_VERSION}"
BUILD_PLATFORMS="${3:-linux/amd64}"  # Add linux/arm64 for multi-platform

# Get build metadata
BUILD_DATE=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
VCS_REF=$(git rev-parse --short HEAD 2>/dev/null || echo "unknown")

# Display build information
echo "============================================"
echo "  Loggy Docker Build"
echo "============================================"
print_info "Image name: ${IMAGE_NAME}"
print_info "Version: ${VERSION}"
print_info "Platforms: ${BUILD_PLATFORMS}"
print_info "Build date: ${BUILD_DATE}"
print_info "Git commit: ${VCS_REF}"
echo "============================================"
echo ""

# Check if Dockerfile exists
if [ ! -f "Dockerfile.optimized" ]; then
    print_error "Dockerfile.optimized not found!"
    exit 1
fi

# Check if docker is available
if ! command -v docker &> /dev/null; then
    print_error "Docker is not installed or not in PATH"
    exit 1
fi

# Build the image
print_info "Building Docker image..."
docker build \
    -f Dockerfile.optimized \
    --build-arg APP_VERSION="${VERSION}" \
    --build-arg BUILD_DATE="${BUILD_DATE}" \
    --build-arg VCS_REF="${VCS_REF}" \
    --platform "${BUILD_PLATFORMS}" \
    -t "${IMAGE_NAME}:${VERSION}" \
    -t "${IMAGE_NAME}:latest" \
    .

if [ $? -eq 0 ]; then
    print_success "Docker image built successfully!"
else
    print_error "Docker build failed!"
    exit 1
fi

# Display built images
echo ""
print_info "Built images:"
docker images | grep "${IMAGE_NAME}" | head -n 5

# Display image size
IMAGE_SIZE=$(docker images "${IMAGE_NAME}:latest" --format "{{.Size}}")
print_info "Image size: ${IMAGE_SIZE}"

echo ""
print_success "Build complete!"
echo ""
echo "To test the image locally:"
echo "  docker-compose -f docker-compose.simple.yml up"
echo ""
echo "To push to Docker Hub:"
echo "  docker push ${IMAGE_NAME}:${VERSION}"
echo "  docker push ${IMAGE_NAME}:latest"
echo ""
echo "To run the image directly:"
echo "  docker run -d -p 8181:5000 \\"
echo "    -v \$(pwd)/data:/app/data \\"
echo "    -v \$(pwd)/logs:/app/logs \\"
echo "    -v \$(pwd)/exports:/app/exports \\"
echo "    -e ANTHROPIC_API_KEY=your-key-here \\"
echo "    ${IMAGE_NAME}:${VERSION}"
echo ""
