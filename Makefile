# Makefile for Raspberry Pi Kubernetes Cluster Management
.PHONY: help install monitoring connectivity maintenance ping setup-staging setup-production

# Default environment
ENV ?= production
INVENTORY = inventories/$(ENV)/hosts.yml
VAULT_FILE = pass.vault

# Colors for output
RED = \033[0;31m
GREEN = \033[0;32m
YELLOW = \033[1;33m
BLUE = \033[0;34m
NC = \033[0m # No Color

help: ## Show this help message
	@echo "$(BLUE)Raspberry Pi Kubernetes Cluster Management$(NC)"
	@echo "$(YELLOW)Available commands:$(NC)"
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  $(GREEN)%-20s$(NC) %s\n", $$1, $$2}' $(MAKEFILE_LIST)

ping: ## Test connectivity to all hosts
	@echo "$(YELLOW)Testing connectivity to $(ENV) environment...$(NC)"
	ansible all -i $(INVENTORY) -m ping --vault-password-file $(VAULT_FILE)

connectivity: ## Run comprehensive connectivity tests
	@echo "$(YELLOW)Running connectivity tests on $(ENV) environment...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/connectivity.yml --vault-password-file $(VAULT_FILE)

monitoring: ## Install and configure monitoring stack (Glances)
	@echo "$(YELLOW)Setting up monitoring on $(ENV) environment...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/monitoring.yml --vault-password-file $(VAULT_FILE)

install: ## Full cluster installation
	@echo "$(YELLOW)Installing full cluster on $(ENV) environment...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/site.yml --vault-password-file $(VAULT_FILE)

maintenance: ## Run maintenance tasks
	@echo "$(YELLOW)Running maintenance tasks on $(ENV) environment...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/maintenance.yml --vault-password-file $(VAULT_FILE)

reboot: ## Reboot all hosts
	@echo "$(RED)Rebooting all hosts in $(ENV) environment...$(NC)"
	ansible-playbook -i $(INVENTORY) configure_cluster.yml --vault-password-file $(VAULT_FILE) --tags reboot

update: ## Update all packages on hosts
	@echo "$(YELLOW)Updating packages on $(ENV) environment...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/maintenance.yml --vault-password-file $(VAULT_FILE) --tags update

cleanup: ## Clean up temporary files and caches
	@echo "$(YELLOW)Cleaning up temporary files...$(NC)"
	rm -rf /tmp/ansible_facts_cache/
	rm -f logs/*.log

# Environment-specific targets
setup-production: ## Setup production environment
	@echo "$(GREEN)Setting up production environment...$(NC)"
	$(MAKE) install ENV=production

setup-staging: ## Setup staging environment  
	@echo "$(GREEN)Setting up staging environment...$(NC)"
	$(MAKE) install ENV=staging

# Group-specific targets
masters: ## Run playbook only on master nodes
	@echo "$(YELLOW)Running on master nodes only...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/site.yml --vault-password-file $(VAULT_FILE) --limit masters

workers: ## Run playbook only on worker nodes
	@echo "$(YELLOW)Running on worker nodes only...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/site.yml --vault-password-file $(VAULT_FILE) --limit workers

monitor: ## Run playbook only on monitor nodes
	@echo "$(YELLOW)Running on monitor nodes only...$(NC)"
	ansible-playbook -i $(INVENTORY) playbooks/site.yml --vault-password-file $(VAULT_FILE) --limit monitor

# Utility targets
lint: ## Lint all YAML files
	@echo "$(YELLOW)Linting YAML files...$(NC)"
	find . -name "*.yml" -o -name "*.yaml" | xargs yamllint

encrypt: ## Encrypt a new vault file
	@echo "$(YELLOW)Creating new encrypted vault file...$(NC)"
	ansible-vault create --vault-password-file $(VAULT_FILE) new_vault.yml

decrypt: ## Decrypt vault file for editing
	@echo "$(YELLOW)Decrypting vault file for editing...$(NC)"
	ansible-vault edit --vault-password-file $(VAULT_FILE) $(INVENTORY)

status: ## Show cluster status
	@echo "$(BLUE)Cluster Status$(NC)"
	@echo "Environment: $(ENV)"
	@echo "Inventory: $(INVENTORY)"
	@echo "Vault file: $(VAULT_FILE)"
