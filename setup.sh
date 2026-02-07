#!/bin/bash

# Raspberry Pi Kubernetes Cluster Setup Script
# This script helps initialize the project environment

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Project information
PROJECT_NAME="Raspberry Pi Kubernetes Cluster"
REQUIRED_ANSIBLE_VERSION="4.0.0"

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  $PROJECT_NAME Setup${NC}"
echo -e "${BLUE}========================================${NC}"

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Function to compare versions
version_ge() {
    printf '%s\n%s\n' "$2" "$1" | sort -V -C
}

# Check if running on supported OS
check_os() {
    echo -e "${YELLOW}Checking operating system...${NC}"
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        echo -e "${GREEN}✓ Linux detected${NC}"
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        echo -e "${GREEN}✓ macOS detected${NC}"
    else
        echo -e "${RED}✗ Unsupported OS: $OSTYPE${NC}"
        exit 1
    fi
}

# Check Python installation
check_python() {
    echo -e "${YELLOW}Checking Python installation...${NC}"
    if command_exists python3; then
        PYTHON_VERSION=$(python3 --version | cut -d' ' -f2)
        echo -e "${GREEN}✓ Python3 found: $PYTHON_VERSION${NC}"
    else
        echo -e "${RED}✗ Python3 not found${NC}"
        echo -e "${YELLOW}Please install Python3 first${NC}"
        exit 1
    fi
}

# Check pip installation
check_pip() {
    echo -e "${YELLOW}Checking pip installation...${NC}"
    if command_exists pip3; then
        echo -e "${GREEN}✓ pip3 found${NC}"
    else
        echo -e "${RED}✗ pip3 not found${NC}"
        echo -e "${YELLOW}Installing pip3...${NC}"
        if [[ "$OSTYPE" == "linux-gnu"* ]]; then
            sudo apt update && sudo apt install -y python3-pip
        elif [[ "$OSTYPE" == "darwin"* ]]; then
            curl https://bootstrap.pypa.io/get-pip.py | python3
        fi
    fi
}

# Install Python requirements
install_python_requirements() {
    echo -e "${YELLOW}Installing Python requirements...${NC}"
    if [ -f "requirements.txt" ]; then
        pip3 install --user -r requirements.txt
        echo -e "${GREEN}✓ Python requirements installed${NC}"
    else
        echo -e "${RED}✗ requirements.txt not found${NC}"
        exit 1
    fi
}

# Check Ansible installation
check_ansible() {
    echo -e "${YELLOW}Checking Ansible installation...${NC}"
    if command_exists ansible; then
        ANSIBLE_VERSION=$(ansible --version | head -n1 | cut -d' ' -f3 | cut -d']' -f1 | cut -d'[' -f1)
        echo -e "${GREEN}✓ Ansible found: $ANSIBLE_VERSION${NC}"
        
        if version_ge "$ANSIBLE_VERSION" "$REQUIRED_ANSIBLE_VERSION"; then
            echo -e "${GREEN}✓ Ansible version is compatible${NC}"
        else
            echo -e "${YELLOW}⚠ Ansible version $ANSIBLE_VERSION is older than recommended $REQUIRED_ANSIBLE_VERSION${NC}"
        fi
    else
        echo -e "${RED}✗ Ansible not found${NC}"
        echo -e "${YELLOW}Ansible will be installed via pip${NC}"
    fi
}

# Install Ansible Galaxy requirements
install_galaxy_requirements() {
    echo -e "${YELLOW}Installing Ansible Galaxy requirements...${NC}"
    if [ -f "requirements.yml" ]; then
        ansible-galaxy install -r requirements.yml --force
        echo -e "${GREEN}✓ Galaxy requirements installed${NC}"
    else
        echo -e "${YELLOW}⚠ requirements.yml not found, skipping Galaxy requirements${NC}"
    fi
}

# Create vault password file
setup_vault() {
    echo -e "${YELLOW}Setting up Ansible Vault...${NC}"
    if [ ! -f "pass.vault" ]; then
        echo -e "${YELLOW}Creating vault password file...${NC}"
        read -s -p "Enter vault password: " VAULT_PASSWORD
        echo
        echo "$VAULT_PASSWORD" > pass.vault
        chmod 600 pass.vault
        echo -e "${GREEN}✓ Vault password file created${NC}"
    else
        echo -e "${GREEN}✓ Vault password file already exists${NC}"
    fi
}

# Create logs directory
setup_directories() {
    echo -e "${YELLOW}Setting up directories...${NC}"
    mkdir -p logs collections
    echo -e "${GREEN}✓ Directories created${NC}"
}

# Test connectivity
test_connectivity() {
    echo -e "${YELLOW}Testing connectivity to hosts...${NC}"
    if [ -f "inventories/production/hosts.yml" ] && [ -f "pass.vault" ]; then
        if ansible all -i inventories/production/hosts.yml -m ping --vault-password-file pass.vault >/dev/null 2>&1; then
            echo -e "${GREEN}✓ All hosts are reachable${NC}"
        else
            echo -e "${YELLOW}⚠ Some hosts may not be reachable${NC}"
            echo -e "${YELLOW}  Run 'make ping' to test connectivity${NC}"
        fi
    else
        echo -e "${YELLOW}⚠ Inventory or vault file missing, skipping connectivity test${NC}"
    fi
}

# Display next steps
show_next_steps() {
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}  Setup Complete!${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo -e "${GREEN}Next steps:${NC}"
    echo -e "1. Review and update inventory: ${YELLOW}inventories/production/hosts.yml${NC}"
    echo -e "2. Test connectivity: ${YELLOW}make ping${NC}"
    echo -e "3. Run connectivity tests: ${YELLOW}make connectivity${NC}"
    echo -e "4. Deploy monitoring: ${YELLOW}make monitoring${NC}"
    echo -e "5. Full cluster deployment: ${YELLOW}make install${NC}"
    echo
    echo -e "${GREEN}Available commands:${NC}"
    echo -e "  ${YELLOW}make help${NC}     - Show all available commands"
    echo -e "  ${YELLOW}make ping${NC}     - Test host connectivity"
    echo -e "  ${YELLOW}make install${NC}  - Full cluster installation"
    echo
    echo -e "${GREEN}Documentation:${NC}"
    echo -e "  ${YELLOW}README.md${NC}     - Comprehensive project documentation"
    echo -e "${BLUE}========================================${NC}"
}

# Main execution
main() {
    check_os
    check_python
    check_pip
    install_python_requirements
    check_ansible
    install_galaxy_requirements
    setup_vault
    setup_directories
    test_connectivity
    show_next_steps
}

# Run main function
main "$@"
